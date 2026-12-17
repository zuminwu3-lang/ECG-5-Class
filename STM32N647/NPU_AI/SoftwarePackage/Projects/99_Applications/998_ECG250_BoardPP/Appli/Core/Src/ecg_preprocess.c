/* Original 500->250 Hz resample_poly(1,2), Kaiser8.6, line extrapolation.
 * float32 multiply/add order matches scipy upfirdn; FMA contraction disabled. */
#include "ecg_preprocess.h"
#include "ecg_preprocess_config.h"
#include <math.h>
int ecg_preprocess_to_int8(const float *raw,int8_t *out){
 for(int i=0;i<60000;i++)if(!isfinite(raw[i]))return 0;
 for(int c=0;c<12;c++){
  const float *x=raw+c*5000;float slope=(x[4999]-x[0])/4999.0f;
  for(int j=0;j<2500;j++){
   int t=2*(j+11);float sum=0.0f;
   for(int k=42;k>=0;k--){int i=t-k;float v=i<0?x[0]+slope*(float)i:i>=5000?x[4999]+slope*(float)(i-4999):x[i];sum+=v*fir[k];}
   float z=(sum-train_mean[c])/train_std[c];float q=nearbyintf(z/INPUT_SCALE);
   if(!isfinite(q))return 0;
   if(q>127.0f)q=127.0f;
   if(q< -128.0f)q=-128.0f;
   out[c*2500+j]=(int8_t)q;
  }
 }return 1;
}
