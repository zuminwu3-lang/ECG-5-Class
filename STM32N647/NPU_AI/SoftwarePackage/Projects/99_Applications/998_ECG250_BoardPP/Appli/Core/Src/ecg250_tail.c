/* Original frozen QDQ average/classifier/logit boundary on M55. */
#include "ecg250_tail.h"
#include "ecg250_tail_data.h"
#include <math.h>
static float qdq(float x,float scale,float zero){float q=nearbyintf(x/scale)+zero;if(q>127.0f)q=127.0f;if(q< -128.0f)q=-128.0f;return (q-zero)*scale;}
void ecg250_tail(int member,const int32_t sum[128],float probabilities[5]){
 static float features[128];
 for(int c=0;c<128;c++)features[c]=qdq(((float)sum[c])* (tail_output_scale[member]/2500.0f),tail_mean_scale[member],tail_mean_zero[member]);
 for(int o=0;o<5;o++){
  float z=0;for(int c=0;c<128;c++)z+=features[c]*tail_weight[member][o][c];z+=tail_bias[member][o];
  z=qdq(z,tail_logit_scale[member],tail_logit_zero[member]);
  probabilities[o]=z>=0?1.0f/(1.0f+expf(-z)):expf(z)/(1.0f+expf(z));
 }
}
