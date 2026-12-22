DEVICE_PATH := device/itel/S666LN
include device/transsion/mt6789-common/BoardConfigCommon.mk

TARGET_OTA_ASSERT_DEVICE := S666LN,Itel-S666LN
BOARD_DTB_SIZE := 200341
BOARD_MAIN_SIZE := 9122611200
BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_KERNEL_PAGESIZE := 4096
BOARD_BOOTCONFIG :=
TW_BRIGHTNESS_PATH := /sys/class/leds/lcd-backlight/brightness
# S666LN lcd-backlight exposes an 8-bit LED class interface.
TW_MAX_BRIGHTNESS := 255
TW_DEFAULT_BRIGHTNESS := 102
