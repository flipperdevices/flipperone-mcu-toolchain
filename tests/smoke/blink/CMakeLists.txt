# Minimal RP2350 project for the bundle smoke test. It exercises the Arm GCC toolchain,
# the Pico SDK with TinyUSB (USB stdio), pioasm (a PIO program) and picotool (UF2 output).
# Its blink.uf2 must be the same on every platform: paths are mapped, and newlib's printf
# links the library code that carries newlib's own build paths.
cmake_minimum_required(VERSION 3.13)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)  # for the clangd check

if(NOT PICO_SDK_PATH)
    set(PICO_SDK_PATH "$ENV{PICO_SDK_PATH}")
endif()
set(PICO_BOARD pico2)
include("${PICO_SDK_PATH}/external/pico_sdk_import.cmake")

project(blink C CXX ASM)
add_compile_options(
    "-ffile-prefix-map=${CMAKE_SOURCE_DIR}=/src"
    "-ffile-prefix-map=${CMAKE_BINARY_DIR}=/build"
    "-ffile-prefix-map=${PICO_SDK_PATH}=/sdk")
if(PICO_TOOLCHAIN_PATH)
    add_compile_options("-ffile-prefix-map=${PICO_TOOLCHAIN_PATH}=/toolchain")
endif()
pico_sdk_init()

add_executable(blink blink.c)
pico_generate_pio_header(blink ${CMAKE_CURRENT_LIST_DIR}/blink.pio)
target_link_libraries(blink pico_stdlib hardware_pio)
pico_enable_stdio_usb(blink 1)
pico_enable_stdio_uart(blink 0)
pico_set_printf_implementation(blink compiler)
pico_add_extra_outputs(blink)
