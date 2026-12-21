/* SPDX-License-Identifier: GPL-2.0 */
/* Non-cyclic, explicitly owned DMA pages. Bench only; FPGA epoch control required. */
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/dmaengine.h>
#include <linux/dma-mapping.h>
#include <linux/miscdevice.h>
#include <linux/fs.h>
#include <linux/mutex.h>
#include <linux/wait.h>
#include <linux/uaccess.h>
#include <linux/of.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/jiffies.h>
#include <linux/slab.h>
#include <linux/device.h>
#include <linux/string.h>
#include <linux/pid.h>
#include <linux/sched/signal.h>
#include <asm/unaligned.h>

#define PMW_PAGE 8192
#define PMW_SLOTS 256
#define PMW_REG_ID 0x00
#define PMW_REG_ABI 0x04
#define PMW_REG_PROFILE 0x08
#define PMW_REG_STATUS 0x0c
#define PMW_REG_EPOCH 0x10
#define PMW_REG_CMD 0x14
#define PMW_REG_ROUTES 0x18
#define PMW_REG_ROUTE_READBACK 0x1c
#define PMW_MAX_ROUTES 36
#define PMW_ROUTE_BIN 0x1ff
#define PMW_ROUTE_DIGITAL BIT(9)
#define PMW_ROUTE_ENTRY_VALID BIT(10)
#define PMW_ROUTE_ACTIVE BIT(16)
#define PMW_ROUTE_BUSY BIT(17)
#define PMW_ROUTE_ERROR BIT(18)
#define PMW_ROUTE_BEGIN 0x10000000
#define PMW_ROUTE_WRITE 0x20000000
#define PMW_ROUTE_COMMIT 0x30000000
#define PMW_ROUTE_SELECT 0x40000000
#define PMW_ID 0x504d5731
#define PMW_RUNNING BIT(0)
#define PMW_READY BIT(1)
#define PMW_FAULT BIT(2)
#define PMW_MAGIC 0x0000000131444d50ULL
struct pmw_rx;
struct pmw_slot {
	struct pmw_rx *rx;
	void *data;
	dma_addr_t addr;
	dma_cookie_t cookie;
	bool ready;
};
struct pmw_rx {
	struct dma_chan *chan;
	struct miscdevice misc;
	struct mutex lock;
	wait_queue_head_t wait;
	struct pmw_slot slots[PMW_SLOTS];
	u64 sequence;
	unsigned int offset;
	bool opened, failed, dynamic_routes;
	u32 routes[PMW_MAX_ROUTES];
	unsigned int route_count;
	struct pid *route_owner;
	void __iomem *regs;
	u32 profile, route_capacity;
};
static void pmw_complete(void *arg)
{
	struct pmw_slot *slot = arg;
	smp_store_release(&slot->ready, true);
	wake_up_interruptible(&slot->rx->wait);
}
static int pmw_submit(struct pmw_rx *rx, struct pmw_slot *slot)
{
	struct dma_async_tx_descriptor *desc;
	WRITE_ONCE(slot->ready, false);
	desc = dmaengine_prep_slave_single(rx->chan, slot->addr, PMW_PAGE,
					DMA_DEV_TO_MEM, DMA_PREP_INTERRUPT | DMA_CTRL_ACK);
	if (!desc)
		return -EIO;
	desc->callback = pmw_complete;
	desc->callback_param = slot;
	slot->cookie = dmaengine_submit(desc);
	return dma_submit_error(slot->cookie) ? -EIO : 0;
}
static bool pmw_hw_failed(struct pmw_rx *rx)
{
	u32 status = readl(rx->regs + PMW_REG_STATUS);
	return (status & PMW_FAULT) || !(status & PMW_RUNNING);
}
static int pmw_stop(struct pmw_rx *rx)
{
	writel(0, rx->regs + PMW_REG_CMD);
	readl(rx->regs + PMW_REG_STATUS);
	return dmaengine_terminate_sync(rx->chan);
}
/* Caller owns rx->lock and is stopped; never trust writable plan state alone. */
static bool pmw_routes_match(struct pmw_rx *rx, const u32 *words,
			    unsigned int count)
{
	u32 status, expected;
	unsigned int i, digital = 0;

	if (!count)
		return false;
	for (i = 0; i < count; i++)
		digital += !!(words[i] & PMW_ROUTE_DIGITAL);
	expected = PMW_ROUTE_ACTIVE | (digital << 8) | count;
	status = readl(rx->regs + PMW_REG_ROUTES);
	if ((status & (PMW_ROUTE_ACTIVE | PMW_ROUTE_BUSY |
		       PMW_ROUTE_ERROR | 0xffff)) != expected)
		return false;
	for (i = 0; i < count; i++) {
		writel(PMW_ROUTE_SELECT | i, rx->regs + PMW_REG_ROUTES);
		status = readl(rx->regs + PMW_REG_ROUTE_READBACK);
		if (status != (PMW_ROUTE_ENTRY_VALID | words[i]))
			return false;
	}
	return true;
}

/* Root-only bench configuration, one transaction. Does not retune the radio. */
static ssize_t routes_store(struct device *dev, struct device_attribute *attr,
			    const char *buf, size_t size)
{
	struct pmw_rx *rx = dev_get_drvdata(dev);
	u32 words[PMW_MAX_ROUTES], status;
	unsigned int count = 0, i;
	char *copy, *cursor, *word;
	int ret = -EINVAL;

	if (!size || size > rx->route_capacity * 5 || memchr(buf, '\0', size))
		return -EINVAL;
	copy = kmemdup_nul(buf, size, GFP_KERNEL);
	if (!copy)
		return -ENOMEM;
	cursor = copy;
	while ((word = strsep(&cursor, " \t\r\n"))) {
		if (!*word)
			continue;
		if (count == rx->route_capacity || kstrtou32(word, 10, &words[count]) ||
		    words[count] > (PMW_ROUTE_BIN | PMW_ROUTE_DIGITAL) ||
		    (count && (words[count] & PMW_ROUTE_BIN) <=
			      (words[count - 1] & PMW_ROUTE_BIN)))
			goto free;
		count++;
	}
	if (!count)
		goto free;
	mutex_lock(&rx->lock);
	if (rx->opened) {
		ret = -EBUSY;
		goto unlock;
	}
	ret = pmw_stop(rx);
	if (ret)
		goto unlock;
	ret = readl_poll_timeout(rx->regs + PMW_REG_STATUS, status,
				 status == PMW_READY, 10, 100000);
	if (ret)
		goto unlock;
	rx->route_count = 0;
	put_pid(rx->route_owner);
	rx->route_owner = NULL;
	writel(PMW_ROUTE_BEGIN | count, rx->regs + PMW_REG_ROUTES);
	status = readl(rx->regs + PMW_REG_ROUTES);
	if (!(status & PMW_ROUTE_BUSY) || status & PMW_ROUTE_ERROR)
		goto rejected;
	for (i = 0; i < count; i++) {
		writel(PMW_ROUTE_WRITE | words[i], rx->regs + PMW_REG_ROUTES);
		status = readl(rx->regs + PMW_REG_ROUTES);
		if (!(status & PMW_ROUTE_BUSY) || status & PMW_ROUTE_ERROR)
			goto rejected;
	}
	writel(PMW_ROUTE_COMMIT, rx->regs + PMW_REG_ROUTES);
	if (!pmw_routes_match(rx, words, count))
		goto rejected;
	memcpy(rx->routes, words, count * sizeof(words[0]));
	rx->route_count = count;
	rx->route_owner = get_pid(task_tgid(current));
	ret = size;
	goto unlock;
rejected:
	ret = -EIO;
unlock:
	mutex_unlock(&rx->lock);
free:
	kfree(copy);
	return ret;
}
static DEVICE_ATTR_WO(routes);
static ssize_t route_capacity_show(struct device *dev,
				   struct device_attribute *attr, char *buf)
{
	struct pmw_rx *rx = dev_get_drvdata(dev);

	return sprintf(buf, "%u\n", rx->route_capacity);
}
static DEVICE_ATTR_RO(route_capacity);

static int pmw_open(struct inode *inode, struct file *file)
{
	struct pmw_rx *rx = container_of(file->private_data, struct pmw_rx, misc);
	unsigned int i;
	u32 status, epoch;
	int ret = 0;
	mutex_lock(&rx->lock);
	if (rx->opened) {
		ret = -EBUSY;
		goto out;
	}
	if (readl(rx->regs + PMW_REG_ID) != PMW_ID ||
	    readl(rx->regs + PMW_REG_ABI) != 1 ||
	    readl(rx->regs + PMW_REG_PROFILE) != rx->profile) {
		ret = -ENODEV;
		goto out;
	}
	ret = pmw_stop(rx);
	if (ret)
		goto out;
	ret = readl_poll_timeout(rx->regs + PMW_REG_STATUS, status,
				status == PMW_READY, 10, 100000);
	if (ret)
		goto out;
	if (rx->dynamic_routes) {
		/* The process that compiled the DMA mapping must open the same epoch.
		 * Refcounted identity avoids numeric PID reuse; it also permits a worker
		 * thread in the same process. A later writer invalidates the old lease.
		 */
		if (rx->route_owner != task_tgid(current)) {
			ret = -EACCES;
			goto out;
		}
		put_pid(rx->route_owner);
		rx->route_owner = NULL;
		if (!pmw_routes_match(rx, rx->routes, rx->route_count)) {
			ret = -ENODATA;
			goto out;
		}
	}
	epoch = readl(rx->regs + PMW_REG_EPOCH);
	rx->sequence = 0;
	rx->offset = 0;
	rx->failed = false;
	for (i = 0; i < PMW_SLOTS; i++) {
		ret = pmw_submit(rx, &rx->slots[i]);
		if (ret) {
			pmw_stop(rx);
			goto out;
		}
	}
	dma_async_issue_pending(rx->chan);
	writel(1, rx->regs + PMW_REG_CMD);
	ret = readl_poll_timeout(rx->regs + PMW_REG_STATUS, status,
				(status & PMW_RUNNING) || (status & PMW_FAULT), 10, 100000);
	if (ret || status != PMW_RUNNING ||
	    readl(rx->regs + PMW_REG_EPOCH) != (u32)(epoch + 1)) {
		pmw_stop(rx);
		ret = -EIO;
		goto out;
	}
	rx->opened = true;
	file->private_data = rx;
out:
	mutex_unlock(&rx->lock);
	return ret;
}
static int pmw_release(struct inode *inode, struct file *file)
{
	struct pmw_rx *rx = file->private_data;
	mutex_lock(&rx->lock);
	pmw_stop(rx);
	rx->opened = false;
	mutex_unlock(&rx->lock);
	return 0;
}
static ssize_t pmw_read(struct file *file, char __user *buf, size_t count, loff_t *off)
{
	struct pmw_rx *rx = file->private_data;
	struct pmw_slot *slot;
	struct dma_tx_state state;
	long done;
	unsigned long deadline;
	ssize_t ret;
	size_t n;
	if (!count)
		return 0;
	if (mutex_lock_interruptible(&rx->lock))
		return -ERESTARTSYS;
	if (rx->failed) {
		ret = -EIO;
		goto out;
	}
	slot = &rx->slots[rx->sequence % PMW_SLOTS];
	if (pmw_hw_failed(rx)) {
		ret = -EIO;
		goto fault;
	}
	if (!rx->offset) {
		deadline = jiffies + msecs_to_jiffies(2000);
		while (!smp_load_acquire(&slot->ready)) {
			done = wait_event_interruptible_timeout(rx->wait,
				smp_load_acquire(&slot->ready), msecs_to_jiffies(20));
			if (done < 0 || pmw_hw_failed(rx) || time_after_eq(jiffies, deadline)) {
				ret = done < 0 ? done : pmw_hw_failed(rx) ? -EIO : -ETIMEDOUT;
				goto fault;
			}
		}
		if (pmw_hw_failed(rx)) {
			ret = -EIO;
			goto fault;
		}
		memset(&state, 0, sizeof(state));
		if (dmaengine_tx_status(rx->chan, slot->cookie, &state) != DMA_COMPLETE ||
		    state.residue || get_unaligned_le64(slot->data) != PMW_MAGIC ||
		    get_unaligned_le64(slot->data + 8) != rx->sequence ||
		    get_unaligned_le64(slot->data + PMW_PAGE - 8)) {
			ret = -EIO;
			goto fault;
		}
	}
	n = min_t(size_t, count, PMW_PAGE - rx->offset);
	if (copy_to_user(buf, slot->data + rx->offset, n)) {
		ret = -EFAULT;
		goto fault;
	}
	rx->offset += n;
	if (rx->offset == PMW_PAGE) {
		/* Only return ownership after all bytes have been copied. */
		rx->offset = 0;
		rx->sequence++;
		if (pmw_submit(rx, slot)) {
			pmw_stop(rx);
			rx->failed = true;
		} else
			dma_async_issue_pending(rx->chan);
	}
	ret = n;
	goto out;
fault:
	pmw_stop(rx);
	rx->failed = true;
out:
	mutex_unlock(&rx->lock);
	return ret;
}
static const struct file_operations pmw_fops = {
	.owner = THIS_MODULE, .open = pmw_open, .release = pmw_release,
	.read = pmw_read, .llseek = no_llseek,
};
static int pmw_probe(struct platform_device *pdev)
{
	struct pmw_rx *rx;
	struct resource *resource;
	unsigned int i;
	int ret;
	if (!of_property_read_bool(pdev->dev.of_node, "pmw,bench-epoch-controlled"))
		return -ENODEV;
	rx = devm_kzalloc(&pdev->dev, sizeof(*rx), GFP_KERNEL);
	if (!rx)
		return -ENOMEM;
	resource = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	rx->dynamic_routes = of_property_read_bool(pdev->dev.of_node, "pmw,dynamic-routes");
	if (!resource || resource_size(resource) < (rx->dynamic_routes ? 0x20 : 0x18))
		return -EINVAL;
	rx->regs = devm_ioremap_resource(&pdev->dev, resource);
	if (IS_ERR(rx->regs))
		return PTR_ERR(rx->regs);
	if (of_property_read_u32(pdev->dev.of_node, "pmw,profile-id", &rx->profile))
		return -EINVAL;
	if (readl(rx->regs + PMW_REG_ID) != PMW_ID ||
	    readl(rx->regs + PMW_REG_ABI) != 1 ||
	    readl(rx->regs + PMW_REG_PROFILE) != rx->profile)
		return -ENODEV;
	rx->route_capacity = PMW_MAX_ROUTES;
	if (rx->dynamic_routes &&
	    of_find_property(pdev->dev.of_node, "pmw,route-capacity", NULL)) {
		if (of_property_read_u32(pdev->dev.of_node, "pmw,route-capacity",
					 &rx->route_capacity) ||
		    (rx->route_capacity != 30 && rx->route_capacity != PMW_MAX_ROUTES))
			return -EINVAL;
	}
	rx->chan = dma_request_chan(&pdev->dev, "rx");
	if (IS_ERR(rx->chan))
		return PTR_ERR(rx->chan);
	for (i = 0; i < PMW_SLOTS; i++) {
		rx->slots[i].rx = rx;
		rx->slots[i].data = dma_alloc_coherent(rx->chan->device->dev,
			PMW_PAGE, &rx->slots[i].addr, GFP_KERNEL);
		if (!rx->slots[i].data) {
			ret = -ENOMEM;
			goto free_slots;
		}
	}
	mutex_init(&rx->lock);
	init_waitqueue_head(&rx->wait);
	rx->misc.minor = MISC_DYNAMIC_MINOR;
	rx->misc.name = "pmw-rx-ring-bench";
	rx->misc.fops = &pmw_fops;
	rx->misc.parent = &pdev->dev;
	rx->misc.mode = 0600;
	ret = misc_register(&rx->misc);
	if (ret)
		goto free_slots;
	if (rx->dynamic_routes) {
		dev_set_drvdata(rx->misc.this_device, rx);
		ret = device_create_file(rx->misc.this_device, &dev_attr_route_capacity);
		if (!ret)
			ret = device_create_file(rx->misc.this_device, &dev_attr_routes);
		if (ret) {
			misc_deregister(&rx->misc);
			goto free_slots;
		}
	}
	return 0;
free_slots:
	while (i--) {
		dma_free_coherent(rx->chan->device->dev, PMW_PAGE,
			rx->slots[i].data, rx->slots[i].addr);
	}
	dma_release_channel(rx->chan);
	return ret;
}
/* Built-in bench driver only. No dynamic unbind or hot removal. */
static const struct of_device_id pmw_of_match[] = {
	{ .compatible = "pmw,rx-ring-bench-v1" }, { }
};
static struct platform_driver pmw_driver = {
	.probe = pmw_probe,
	.driver = { .name = "pmw-rx-ring-bench", .of_match_table = pmw_of_match,
		    .suppress_bind_attrs = true },
};
builtin_platform_driver(pmw_driver);
MODULE_LICENSE("GPL");
