#include <cstdio>
#include <vector>
#include <cmath>
#include "ia_enlace.hpp"
int main(){ FILE*fi=fopen("sesion.txt","r"); int na,np_; if(fscanf(fi,"%d %d",&na,&np_)!=2) return 1;
 std::vector<long> a(na); for(auto&x:a) if(fscanf(fi,"%ld",&x)!=1) return 1;
 IAEnlace ia; size_t k=0; double md[5]={0}; int malos=0;
 for(int p=0;p<np_;p++){ long t0; float r[5]; if(fscanf(fi,"%ld %f %f %f %f %f",&t0,&r[0],&r[1],&r[2],&r[3],&r[4])!=6) return 1;
   while(k<a.size() && a[k]<=t0){ ia.latido((uint32_t)a[k]); k++; }
   float f[6]; ia.caracteristicas((uint32_t)t0,f);
   for(int i=0;i<5;i++){ double d=fabs(f[i]-r[i]); if(i==4){ if(d>1.0) malos++; continue;} if(i!=3) d/= (fabs(r[i])>1?fabs(r[i]):1); if(d>md[i]) md[i]=d; } }
 printf("desde con diferencia >1 ms: %d\n",malos); printf("puntos %d | error relativo max: media %.1e desv %.1e max %.1e | fraccion %.1e | desde %.1e\n",np_,md[0],md[1],md[2],md[3],md[4]);
 IAEnlace b; uint32_t t=0; for(int i=0;i<17;i++){b.latido(t); t+=350;} b.rssi(-24);
 uint8_t c1=b.inferir(t-350+200); printf("estable -> clase %d (p=%.2f %.2f %.2f)\n",c1,b.prob[0],b.prob[1],b.prob[2]);
 uint8_t c2=b.inferir(t-350+1800); printf("1.8 s sin latido -> clase %d (p=%.2f %.2f %.2f)\n",c2,b.prob[0],b.prob[1],b.prob[2]);
}
