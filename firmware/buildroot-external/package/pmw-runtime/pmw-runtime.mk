# Local source package. No target-side pip, network or firmware update.
PMW_RUNTIME_VERSION = development
PMW_RUNTIME_SITE = $(BR2_EXTERNAL_PMW_PATH)/../..
PMW_RUNTIME_SITE_METHOD = local
PMW_RUNTIME_DEPENDENCIES = python3
PMW_RUNTIME_LICENSE = Proprietary
define PMW_RUNTIME_INSTALL_TARGET_CMDS
	mkdir -p $(TARGET_DIR)/opt/pmw/pmw $(TARGET_DIR)/opt/pmw/protocol $(TARGET_DIR)/opt/pmw/config $(TARGET_DIR)/opt/pmw/tools
	$(INSTALL) -m 0644 $(@D)/pmw/*.py $(@D)/pmw/*.html $(@D)/pmw/*.js $(TARGET_DIR)/opt/pmw/pmw/
	$(INSTALL) -m 0644 $(@D)/protocol/*.py $(TARGET_DIR)/opt/pmw/protocol/
	$(INSTALL) -m 0644 $(@D)/config/*.json $(TARGET_DIR)/opt/pmw/config/
	$(INSTALL) -m 0644 $(@D)/tools/pluto_runtime.py $(@D)/tools/pluto_ui_probe.py $(TARGET_DIR)/opt/pmw/tools/
	$(INSTALL) -D -m 0755 $(BR2_EXTERNAL_PMW_PATH)/package/pmw-runtime/pmw-runtime $(TARGET_DIR)/usr/bin/pmw-runtime
endef
$(eval $(generic-package))
