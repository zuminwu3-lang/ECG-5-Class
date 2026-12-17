################################################################################
# Automatically-generated file. Do not edit!
# Toolchain: GNU Tools for STM32 (14.3.rel1)
################################################################################

# Add inputs and outputs from these tool invocations to the build variables 
C_SRCS += \
C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core/Src/system_stm32n6xx_s.c 

OBJS += \
./Drivers/CMSIS/system_stm32n6xx_s.o 

C_DEPS += \
./Drivers/CMSIS/system_stm32n6xx_s.d 


# Each subdirectory must supply rules for building sources it contributes
Drivers/CMSIS/system_stm32n6xx_s.o: C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core/Src/system_stm32n6xx_s.c Drivers/CMSIS/subdir.mk
	arm-none-eabi-gcc "$<" -mcpu=cortex-m55 -std=gnu11 -DUSE_HAL_DRIVER -DSTM32N647xx -DBSP_UART_RX_DISABLE -DLL_ATON_PLATFORM=LL_ATON_PLAT_STM32N6 -DLL_ATON_OSAL=LL_ATON_OSAL_BARE_METAL -DLL_ATON_SW_FALLBACK -c -I../../../Appli/Core/Inc -I../../../Secure_nsclib -I../../../../../../STM32Cube_FW_N6_V1.0.0/Drivers/STM32N6xx_HAL_Driver/Inc -I../../../../../../STM32Cube_FW_N6_V1.0.0/Drivers/CMSIS/Device/ST/STM32N6xx/Include -I../../../../../../STM32Cube_FW_N6_V1.0.0/Drivers/STM32N6xx_HAL_Driver/Inc/Legacy -I../../../../../../STM32Cube_FW_N6_V1.0.0/Drivers/CMSIS/Include -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Drivers/BSP/NORFlash" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Drivers/BSP/HyperRAM" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Drivers/BSP/LED" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Drivers/BSP/LCD" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Drivers/BSP/BUS" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Drivers/BSP/UART" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/STM32Cube_FW_N6_V1.0.0/Drivers/CMSIS/DSP/Include" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/STM32_MW_ISP/isp/Inc" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/STM32_MW_ISP/evision/Inc" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/STM32_MW_ISP" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/STM32_MW_CAMERA" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/STM32_MW_CAMERA/sensors" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/STM32_MW_CAMERA/sensors/imx335" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/STM32_MW_CAMERA" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/AI/Inc" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/AI/Npu/ll_aton" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/AI/Npu/Devices/STM32N6XX" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Middlewares/STM32_VISION_MODELS_PP/Inc" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/STM32Cube_FW_N6_V1.0.0/Utilities/lcd" -I"C:/STUDY/ecg5/ptbxl-ecg-analysis-main/NPU_AI_Reproduce/cubeide_build/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Model" -Os -ffunction-sections -fdata-sections -Wall -ffp-contract=off -fno-fast-math -DLL_ATON_DBG_BUFFER_INFO_EXCLUDED=1 -fstack-usage -fcyclomatic-complexity -mcmse -MMD -MP -MF"$(@:%.o=%.d)" -MT"$@" --specs=nano.specs -mfpu=fpv5-d16 -mfloat-abi=hard -mthumb -o "$@"

clean: clean-Drivers-2f-CMSIS

clean-Drivers-2f-CMSIS:
	-$(RM) ./Drivers/CMSIS/system_stm32n6xx_s.cyclo ./Drivers/CMSIS/system_stm32n6xx_s.d ./Drivers/CMSIS/system_stm32n6xx_s.o ./Drivers/CMSIS/system_stm32n6xx_s.su

.PHONY: clean-Drivers-2f-CMSIS

