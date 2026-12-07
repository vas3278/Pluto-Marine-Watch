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
#include <linux/slab.h>
#include <asm/unaligned.h>

#define PMW_PAGE 8192
#define PMW_SLOTS 256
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
	bool opened, failed, used;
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
static int pmw_open(struct inode *inode, struct file *file)
{
	struct pmw_rx *rx = container_of(file->private_data, struct pmw_rx, misc);
	unsigned int i;
	int ret = 0;
	mutex_lock(&rx->lock);
	/* Until a real reset handshake exists, one acquisition per boot. */
	if (rx->opened || rx->used) {
		ret = -EBUSY;
		goto out;
	}
	rx->used = true;
	rx->sequence = 0;
	rx->offset = 0;
	rx->failed = false;
	for (i = 0; i < PMW_SLOTS; i++) {
		ret = pmw_submit(rx, &rx->slots[i]);
		if (ret) {
			dmaengine_terminate_sync(rx->chan);
			goto out;
		}
	}
	rx->opened = true;
	file->private_data = rx;
	dma_async_issue_pending(rx->chan);
out:
	mutex_unlock(&rx->lock);
	return ret;
}
static int pmw_release(struct inode *inode, struct file *file)
{
	struct pmw_rx *rx = file->private_data;
	mutex_lock(&rx->lock);
	dmaengine_terminate_sync(rx->chan);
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
	if (!rx->offset) {
		done = wait_event_interruptible_timeout(rx->wait,
			smp_load_acquire(&slot->ready), msecs_to_jiffies(2000));
		if (done <= 0) {
			ret = done < 0 ? done : -ETIMEDOUT;
			goto fault;
		}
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
			dmaengine_terminate_sync(rx->chan);
			rx->failed = true;
		} else
			dma_async_issue_pending(rx->chan);
	}
	ret = n;
	goto out;
fault:
	dmaengine_terminate_sync(rx->chan);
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
	unsigned int i;
	int ret;
	if (!of_property_read_bool(pdev->dev.of_node, "pmw,bench-epoch-controlled"))
		return -ENODEV;
	rx = devm_kzalloc(&pdev->dev, sizeof(*rx), GFP_KERNEL);
	if (!rx)
		return -ENOMEM;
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
	if (!ret)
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
