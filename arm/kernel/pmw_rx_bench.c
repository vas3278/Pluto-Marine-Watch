/* SPDX-License-Identifier: GPL-2.0 */
/* PMW development DMA client: single owner, one page in flight.
 * Board reset/status integration required before use.
 * Not a cyclic ring: no silent overwrite of unread pages.
 */
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/dmaengine.h>
#include <linux/dma-mapping.h>
#include <linux/miscdevice.h>
#include <linux/fs.h>
#include <linux/mutex.h>
#include <linux/completion.h>
#include <linux/uaccess.h>
#include <linux/of.h>
#include <linux/slab.h>
#include <linux/unaligned/le_byteshift.h>

#define PMW_PAGE 8192
#define PMW_MAGIC 0x0000000131444d50ULL
struct pmw_rx {
	struct dma_chan *chan;
	struct miscdevice misc;
	struct mutex lock;
	struct completion done;
	void *page;
	dma_addr_t addr;
	u64 sequence;
	bool opened, failed;
};

static void pmw_complete(void *arg)
{
	struct pmw_rx *rx = arg;
	complete(&rx->done);
}

static int pmw_open(struct inode *inode, struct file *file)
{
	struct miscdevice *misc = file->private_data;
	struct pmw_rx *rx = container_of(misc, struct pmw_rx, misc);
	int ret = 0;
	mutex_lock(&rx->lock);
	if (rx->opened)
		ret = -EBUSY;
	else {
		rx->opened = true;
		rx->failed = false;
		rx->sequence = 0;
		file->private_data = rx;
	}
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
	struct dma_async_tx_descriptor *desc;
	dma_cookie_t cookie;
	long done;
	ssize_t ret;
	if (!count)
		return 0;
	if (count < PMW_PAGE)
		return -EINVAL;
	if (mutex_lock_interruptible(&rx->lock))
		return -ERESTARTSYS;
	if (rx->failed) {
		ret = -EIO;
		goto out;
	}
	reinit_completion(&rx->done);
	desc = dmaengine_prep_slave_single(rx->chan, rx->addr, PMW_PAGE,
					DMA_DEV_TO_MEM, DMA_PREP_INTERRUPT | DMA_CTRL_ACK);
	if (!desc) {
		ret = -EIO;
		goto fault;
	}
	desc->callback = pmw_complete;
	desc->callback_param = rx;
	cookie = dmaengine_submit(desc);
	if (dma_submit_error(cookie)) {
		ret = -EIO;
		goto fault;
	}
	dma_async_issue_pending(rx->chan);
	done = wait_for_completion_interruptible_timeout(&rx->done, msecs_to_jiffies(2000));
	if (done <= 0) {
		ret = done < 0 ? done : -ETIMEDOUT;
		goto fault;
	}
	if (dma_async_is_tx_complete(rx->chan, cookie, NULL, NULL) != DMA_COMPLETE ||
	    get_unaligned_le64(rx->page) != PMW_MAGIC ||
	    get_unaligned_le64(rx->page + 8) != rx->sequence ||
	    get_unaligned_le64(rx->page + PMW_PAGE - 8)) {
		ret = -EIO;
		goto fault;
	}
	if (copy_to_user(buf, rx->page, PMW_PAGE)) {
		ret = -EFAULT;
		goto fault;
	}
	rx->sequence++;
	ret = PMW_PAGE;
	goto out;
fault:
	dmaengine_terminate_sync(rx->chan);
	rx->failed = true;
out:
	mutex_unlock(&rx->lock);
	return ret;
}

static const struct file_operations pmw_fops = {
	.owner = THIS_MODULE,
	.open = pmw_open,
	.release = pmw_release,
	.read = pmw_read,
	.llseek = no_llseek,
};

static int pmw_probe(struct platform_device *pdev)
{
	struct pmw_rx *rx;
	int ret;
	rx = devm_kzalloc(&pdev->dev, sizeof(*rx), GFP_KERNEL);
	if (!rx)
		return -ENOMEM;
	/* Intentionally gated: do not bind stock DMA without a verified epoch controller. */
	if (!of_property_read_bool(pdev->dev.of_node, "pmw,bench-epoch-controlled"))
		return -ENODEV;
	rx->chan = dma_request_chan(&pdev->dev, "rx");
	if (IS_ERR(rx->chan))
		return PTR_ERR(rx->chan);
	rx->page = dma_alloc_coherent(rx->chan->device->dev, PMW_PAGE, &rx->addr, GFP_KERNEL);
	if (!rx->page) {
		ret = -ENOMEM;
		goto release;
	}
	mutex_init(&rx->lock);
	init_completion(&rx->done);
	rx->misc.minor = MISC_DYNAMIC_MINOR;
	rx->misc.name = "pmw-rx-bench";
	rx->misc.fops = &pmw_fops;
	rx->misc.parent = &pdev->dev;
	ret = misc_register(&rx->misc);
	if (ret)
		goto free_page;
	platform_set_drvdata(pdev, rx);
	return 0;
free_page:
	dma_free_coherent(rx->chan->device->dev, PMW_PAGE, rx->page, rx->addr);
release:
	dma_release_channel(rx->chan);
	return ret;
}

/* Development-only: no dynamic unbind or hot removal supported.
 * Built-in integration and lifetime handling must precede deployment.
 */
static const struct of_device_id pmw_of_match[] = {
	{ .compatible = "pmw,rx-bench-v1" },
	{ }
};
MODULE_DEVICE_TABLE(of, pmw_of_match);
static struct platform_driver pmw_driver = {
	.probe = pmw_probe,
	.driver = {
		.name = "pmw-rx-bench",
		.of_match_table = pmw_of_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(pmw_driver);
MODULE_LICENSE("GPL");
