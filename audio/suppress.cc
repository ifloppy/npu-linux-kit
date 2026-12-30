// SPDX-License-Identifier: AGPL-3.0-or-later
// 512 padded frequency bins, four planes: real, imaginary, floor power, previous gain.
extern "C" void suppress(float *x, float *y) {
  float raw[512];
  for(int i=0;i<512;i++){
    float a=x[i], b=x[i+512], p=a*a+b*b, n=x[i+1024];
    raw[i]=p>12*n ? 1.f : p>7*n ? .90f : p>4*n ? .68f : p>2*n ? .36f : .12f;
  }
  for(int i=0;i<512;i++){
    float g=(raw[i?i-1:0]+2*raw[i]+raw[i<511?i+1:511])*.25f;
    float last=x[1536+i];
    g=g>last ? .85f*g+.15f*last : .25f*g+.75f*last;
    y[i]=x[i]*g;
    y[i+512]=x[i+512]*g;
    y[i+1024]=g;
  }
}
