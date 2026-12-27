include $(TOPDIR)/rules.mk

PKG_NAME:=eportal-authd
PKG_VERSION:=1.0.0
PKG_RELEASE:=1
PKG_LICENSE:=MIT

include $(INCLUDE_DIR)/package.mk

define Package/eportal-authd
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Captive Portals
  TITLE:=Lightweight C Ruijie ePortal auto-login and keepalive daemon
  DEPENDS:=
endef

define Package/eportal-authd/description
  Zero-dependency pure-C daemon for Ruijie ePortal campus network authentication.
  Supports dynamic redirect queryString capture, textbook RSA-1024 encryption,
  periodic getOnlineUserInfo keepalive, and exponential backoff.
endef

define Package/eportal-authd/conffiles
/etc/config/eportal_auth
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) ./src/* $(PKG_BUILD_DIR)/
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CFLAGS) -Os -Wall -Wextra \
		$(PKG_BUILD_DIR)/main.c \
		$(PKG_BUILD_DIR)/rsa_ruijie.c \
		$(PKG_BUILD_DIR)/http_tiny.c \
		$(PKG_BUILD_DIR)/portal_ruijie.c \
		-o $(PKG_BUILD_DIR)/eportal-authd $(TARGET_LDFLAGS)
endef

define Package/eportal-authd/install
	$(INSTALL_DIR) $(1)/usr/sbin $(1)/etc/config $(1)/etc/init.d
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/eportal-authd $(1)/usr/sbin/eportal-authd
	$(INSTALL_CONF) ./files/etc/config/eportal_auth $(1)/etc/config/eportal_auth
	chmod 600 $(1)/etc/config/eportal_auth
	$(INSTALL_BIN) ./files/etc/init.d/eportal-authd $(1)/etc/init.d/eportal-authd
endef

$(eval $(call BuildPackage,eportal-authd))
