include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/kernel.mk

PKG_NAME:=rkp-ipid
PKG_VERSION:=1.0.0
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define KernelPackage/rkp-ipid
  SECTION:=kernel
  CATEGORY:=Kernel modules
  SUBMENU:=Netfilter Extensions
  TITLE:=IPv4 IP-ID anti-NAT-detection netfilter module (SMP-safe)
  FILES:=$(PKG_BUILD_DIR)/rkp-ipid.ko
  AUTOLOAD:=$(call AutoLoad,99,rkp-ipid)
  KCONFIG:=
endef

define KernelPackage/rkp-ipid/description
  Lightweight IPv4 Netfilter POSTROUTING module based on CHN-beta/rkp-ipid
  with SMP-safe atomic IP-ID sequencing for MT7621 dual-core routers.
  Rewrites IPv4 Identification fields for packets marked with 0x10 (sequential)
  or 0x30 (random) to resist campus network multi-device NAT detection.
endef

EXTRA_KCONFIG:=CONFIG_RKP_IPID=m

EXTRA_CFLAGS:= \
	-DCONFIG_RKP_IPID=1 \
	-DVERSION=$(PKG_RELEASE)

MAKE_OPTS:= \
	$(KERNEL_MAKE_FLAGS) \
	M="$(PKG_BUILD_DIR)" \
	EXTRA_CFLAGS="$(EXTRA_CFLAGS)" \
	$(EXTRA_KCONFIG)

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) ./src/* $(PKG_BUILD_DIR)/
endef

define Build/Compile
	$(MAKE) -C "$(LINUX_DIR)" $(MAKE_OPTS) modules
endef

$(eval $(call KernelPackage,rkp-ipid))
