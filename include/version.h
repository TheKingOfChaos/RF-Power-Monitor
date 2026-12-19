#pragma once

/// Firmware version (semantic versioning), reported in sysDescr and at boot.
/// tools/fw_release.py --test-version builds test images with another one (update site HIL test)
#ifndef FIRMWARE_VERSION
#define FIRMWARE_VERSION "3.10.0"
#endif

// The board revision (ENTITY-MIB entPhysicalHardwareRev) is no longer built in: one image runs on
// every board, and the firmware reads it from flash or GP29 (lib/hw_revision, src/hw_revision_service.cpp)
