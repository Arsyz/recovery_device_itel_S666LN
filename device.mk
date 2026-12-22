$(call inherit-product, device/transsion/mt6789-common/common.mk)

# The original platform fragment supplies the complete 6.12 module set.
PRODUCT_DEFAULT_PROPERTY_OVERRIDES += ro.adb.secure=1
