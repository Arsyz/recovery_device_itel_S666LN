/*
 * Copyright (c) 2020 The Linux Foundation. All rights reserved.
 * SPDX-License-Identifier: BSD-3-Clause
 *
 * Select the UFS boot LUN (preloader A or B) of the next slot. The MediaTek
 * query ioctl on /dev/block/sdc is gone since kernel 6.12, so this sends the
 * same request as the boot HAL of the ROM, through the standard ufs-bsg node.
 */
#define LOG_TAG "android.hardware.boot@1.2-mtkimpl"

#include <endian.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/bsg.h>
#include <stdint.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <android-base/logging.h>

#include "boot_region_control_private.h"

#ifndef SG_IO
#define SG_IO 0x2285
#endif

namespace android {
namespace bootable {
namespace {

constexpr uint32_t kQueryRequest = 0x16;
constexpr uint8_t kStandardWrite = 0x81;
constexpr uint8_t kWriteAttribute = 0x04;
constexpr uint8_t kBootLunEnable = 0x00;

// The kernel names the node bsg/ufs-bsg0. Some ueventd versions drop the folder.
constexpr const char* kNodes[] = {"/dev/bsg/ufs-bsg0", "/dev/ufs-bsg0"};

// Same layout as struct ufs_bsg_request and ufs_bsg_reply in scsi_bsg_ufs.h.
struct Upiu {
    uint8_t header[12];
    uint8_t opcode;
    uint8_t idn;
    uint8_t index;
    uint8_t selector;
    uint16_t reserved;
    uint16_t length;
    uint32_t value;
    uint32_t reserved2[2];
};

struct Request {
    uint32_t msgcode;
    Upiu upiu;
};

struct Reply {
    int32_t result;
    uint32_t received;
    Upiu upiu;
};

static_assert(sizeof(Upiu) == 32, "unexpected UPIU size");
static_assert(sizeof(Request) == 36, "unexpected ufs-bsg request size");
static_assert(sizeof(Reply) == 40, "unexpected ufs-bsg reply size");

bool SetBootLun(uint32_t lun) {
    int fd = -1;
    for (const char* node : kNodes) {
        fd = open(node, O_RDWR | O_CLOEXEC);
        if (fd >= 0) break;
        PLOG(WARNING) << "Cannot open " << node;
    }
    if (fd < 0) return false;

    Request request;
    Reply reply;
    memset(&request, 0, sizeof(request));
    memset(&reply, 0, sizeof(reply));
    request.msgcode = kQueryRequest;
    request.upiu.header[0] = kQueryRequest;
    request.upiu.header[5] = kStandardWrite;
    request.upiu.opcode = kWriteAttribute;
    request.upiu.idn = kBootLunEnable;
    request.upiu.value = htobe32(lun);

    struct sg_io_v4 io;
    memset(&io, 0, sizeof(io));
    io.guard = 'Q';
    io.protocol = BSG_PROTOCOL_SCSI;
    io.subprotocol = BSG_SUB_PROTOCOL_SCSI_TRANSPORT;
    io.request_len = sizeof(request);
    io.request = reinterpret_cast<uintptr_t>(&request);
    io.max_response_len = sizeof(reply);
    io.response = reinterpret_cast<uintptr_t>(&reply);

    int ret = ioctl(fd, SG_IO, &io);
    int error = errno;
    close(fd);
    // Byte 6 of the response header is the query result of the UFS device.
    if (ret != 0 || io.info != 0 || reply.result != 0 || reply.upiu.header[6] != 0) {
        LOG(ERROR) << "Cannot select boot LUN " << lun << ": ioctl " << ret << " errno "
                   << (ret ? error : 0) << " info " << io.info << " result " << reply.result
                   << " response " << static_cast<int>(reply.upiu.header[6]);
        return false;
    }
    LOG(INFO) << "Selected boot LUN " << lun;
    return true;
}

}  // namespace

bool BootControlExt::SetBootRegionSlot(unsigned int slot) {
    if (slot >= 2) {
        LOG(ERROR) << "Wrong slot " << slot;
        return false;
    }
    return SetBootLun(slot + 1);
}

}  // namespace bootable
}  // namespace android
