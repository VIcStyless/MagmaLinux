# magma-wm — build with: make   (needs wlroots 0.20, wlr-protocols, wayland-protocols)
# MAGMA_WLR_SYSROOT=dir  builds against wlroots unpacked in dir (no root needed; see build-packages.sh)
PKGS = wlroots-0.20 wayland-server xkbcommon pixman-1 cairo pangocairo libinput libdrm xcb
ifdef MAGMA_WLR_SYSROOT
PKGCONF = PKG_CONFIG_PATH=$(MAGMA_WLR_SYSROOT)/usr/lib/pkgconfig:$(PKG_CONFIG_PATH) pkg-config
SYS_CFLAGS = -I$(MAGMA_WLR_SYSROOT)/usr/include/wlroots-0.20
SYS_LDFLAGS = -L$(MAGMA_WLR_SYSROOT)/usr/lib -Wl,-rpath-link,$(MAGMA_WLR_SYSROOT)/usr/lib
WLR_PROTOCOLS ?= $(MAGMA_WLR_SYSROOT)/usr/share/wlr-protocols
else
PKGCONF = pkg-config
endif
WLR_PROTOCOLS ?= /usr/share/wlr-protocols
CFLAGS ?= -O2 -g
override CFLAGS += -std=c11 -Wall -Wextra -Wno-unused-parameter -Wno-missing-field-initializers \
          -Wno-format-truncation -DWLR_USE_UNSTABLE -I. $(SYS_CFLAGS) $(shell $(PKGCONF) --cflags $(PKGS))
LIBS = $(SYS_LDFLAGS) $(shell $(PKGCONF) --libs $(PKGS)) -lm
PROTO = wlr-layer-shell-unstable-v1-protocol.h wlr-output-power-management-unstable-v1-protocol.h

all: magma-wm

%-protocol.h: $(WLR_PROTOCOLS)/unstable/%.xml
	wayland-scanner server-header $< $@

magma-wm: magma-wm.c $(PROTO)
	$(CC) $(CFLAGS) $(CPPFLAGS) -o $@ magma-wm.c $(LDFLAGS) $(LIBS)

clean:
	rm -f magma-wm $(PROTO)
.PHONY: all clean
