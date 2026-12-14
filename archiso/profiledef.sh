#!/usr/bin/env bash
# shellcheck disable=SC2034
# Magma Linux archiso profile

iso_name="magma-linux"
iso_label="MAGMA_$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y%m)"
iso_publisher="Magma Linux"
iso_application="Magma Linux Live/Install"
iso_version="${MAGMA_ISO_VERSION:-$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y.%m.%d)}"
install_dir="magma"
bootmodes=('bios.syslinux' 'uefi.systemd-boot')
pacman_conf="pacman.conf"
airootfs_image_type="squashfs"
airootfs_image_tool_options=('-comp' 'zstd' '-Xcompression-level' '15' '-b' '1M')
bootstrap_tarball_compression=('zstd' '-c' '-T0' '--long' '-19')
file_permissions=(
  ["/usr/local/bin/magma-live-setup"]="0:0:755"
)
