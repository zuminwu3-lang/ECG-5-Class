#ifndef AI_ITO_DECODER_H
#define AI_ITO_DECODER_H

#include <stdint.h>

#define AI_ITO_DECODER_ADDRESS 0x70010000u
#define AI_ITO_DECODER_BYTES 110080u
#define AI_ITO_DECODER_CRC32 0xA9333D41u
#define AI_ITO_DECODER_INPUTS 13u
#define AI_ITO_DECODER_OUTPUTS (12u * 32u)

/*
 * Conditional VAE decoder trained off board.  The first five inputs are the
 * one-hot target class and the remaining eight are a deterministic latent code
 * derived from the requested seed.  Output is a normalized 12 x 32 beat.
 */
int ai_ito_decoder_run(unsigned category, uint32_t seed,
                       float output[AI_ITO_DECODER_OUTPUTS]);

#endif
