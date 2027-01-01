# SPDX-License-Identifier: GPL-2.0-only
# Lingkungan Kbuild untuk semua tahap. Perubahan di sini memerlukan lab baru.
export PATH="$WS/toolchain/bin:$PATH"
export ARCH=arm64 LC_ALL=C PYTHONDONTWRITEBYTECODE=1
export KCFLAGS=-D__ANDROID_COMMON_KERNEL__
export KBUILD_BUILD_USER=ramabondanp KBUILD_BUILD_HOST=build-host KBUILD_BUILD_VERSION=1
unset MAKEFLAGS MFLAGS KCONFIG_EXT_PREFIX KBUILD_MIXED_TREE
TOOL_ARGS=(LLVM=1 LLVM_IAS=1 DEPMOD=depmod)
