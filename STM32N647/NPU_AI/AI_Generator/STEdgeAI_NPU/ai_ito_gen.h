/**
  ******************************************************************************
  * @file    ai_ito_gen.h
  * @author  STEdgeAI
  * @date    2026-12-10 08:27:24
  * @brief   Minimal description of the generated c-implemention of the network
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2025-2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  ******************************************************************************
  */
#ifndef LL_ATON_AI_ITO_GEN_H
#define LL_ATON_AI_ITO_GEN_H

/******************************************************************************/
#define LL_ATON_AI_ITO_GEN_C_MODEL_NAME        "ai_ito_gen"
#define LL_ATON_AI_ITO_GEN_ORIGIN_MODEL_NAME   "ai_ito_beat_decoder"

/************************** USER ALLOCATED IOs ********************************/
// No user allocated inputs
// No user allocated outputs

/************************** INPUTS ********************************************/
#define LL_ATON_AI_ITO_GEN_IN_NUM        (1)    // Total number of input buffers
// Input buffer 1 -- Input_0_out_0
#define LL_ATON_AI_ITO_GEN_IN_1_ALIGNMENT   (32)
#define LL_ATON_AI_ITO_GEN_IN_1_SIZE_BYTES  (52)

/************************** OUTPUTS *******************************************/
#define LL_ATON_AI_ITO_GEN_OUT_NUM        (1)    // Total number of output buffers
// Output buffer 1 -- Reshape_12_out_0
#define LL_ATON_AI_ITO_GEN_OUT_1_ALIGNMENT   (32)
#define LL_ATON_AI_ITO_GEN_OUT_1_SIZE_BYTES  (1536)

#endif /* LL_ATON_AI_ITO_GEN_H */
