#pragma once
#include <array>
#include <cmath>
#include <algorithm>
#include <cstdint>
#include "config_recorrido.hpp"

// Nucleo matematico independiente de GPIO. El adaptador fisico valida cada pulso.
// Paso fijo de 5 ms: calcula posiciones continuas y destinos discretos.
// No es un generador temporal de flancos STEP ni firmware instalable.
class SmoothCore {
public:
    using Vec = std::array<double,3>;
    using Pulses = std::array<int32_t,3>;
    static constexpr double dt = .005;
    // Valores iniciales de la ultima configuracion recomendada.
    // conservar_ajustes.py copia maxSpeed y accel de TU firmware 39.
    // Ajuste 46.3: J1 26 grados/s; J2 16 grados/s por vibracion observada.
    // J2 usa rampa de 500 ms. Z conserva 4 mm/s. Calibracion intacta.
    const Vec maxSpeed{{26.0,33.83,4.0}};
    const Vec accel{{64.0,32.0,16.0}};
    const Vec ppm{{1138./90.,798./90.,100.}};
    const Vec limit{{Recorrido::CENTI[0]/100.,Recorrido::CENTI[1]/100.,Recorrido::CENTI[2]/100.}}; // misma ventana que el supervisor
    Vec q{}, v{}, goal{};
    Pulses pos{};
    bool enabled=false, needNeutral=true;
    // Implementacion compatible con C++11 (PlatformIO Arduino).
    template<class T> static T limitar(T x,T lo,T hi) { return std::max(lo,std::min(x,hi)); }
    static double deadzone(double x) {
        if(!std::isfinite(x)) return 0.;
        x=limitar(x,-1.,1.);
        return std::abs(x)<=.2?0.:std::copysign((std::abs(x)-.2)/.8,x);
    }
    bool start(const Pulses& p, bool valid, bool neutral) {
        if(enabled || !valid || !neutral) return false;
        for(int a=0;a<3;++a) {
            double x=double(p[a])*(a==2?-1.:1.);
            if(x<0 || x>Recorrido::maxPulsos(a)) return false;
        }
        pos=p;
        for(int a=0;a<3;++a) q[a]=double(p[a])*(a==2?-1.:1.)/ppm[a];
        v={}; goal={}; needNeutral=true; enabled=true; return true;
    }
    void stop() {enabled=false;needNeutral=true;v={};goal={};}
    // axes ya procesados con deadzone, J1/J2/Z abajo positivos.
    // safe debe proceder de todas las protecciones, incluida vigencia de mando.
    // El resultado es delta discreto por ciclo, NO una cola de pulsos.
    Pulses tick(Vec axes,double scale,bool safe) {
        if(!safe || !std::isfinite(scale)) {stop();return {};}
        for(double a:axes) if(!std::isfinite(a)) {stop();return {};}
        if(!enabled) return {};
        for(auto& a:axes) a=limitar(a,-1.,1.);
        if(needNeutral) {
            if(axes[0]!=0 || axes[1]!=0 || axes[2]!=0) return {};
            needNeutral=false;
        }
        scale=limitar(scale,.25,1.);
        Pulses delta{};
        for(int a=0;a<3;++a) {
            double req=axes[a]*maxSpeed[a]*scale;
            double room=req>0?limit[a]-q[a]:q[a];
            double cap=std::sqrt(2*accel[a]*std::max(0.,room));
            goal[a]=req==0?0.:std::copysign(std::min(std::abs(req),cap),req);
            double nv=v[a]+limitar(goal[a]-v[a],-accel[a]*dt,accel[a]*dt);
            double nq=q[a]+(v[a]+nv)*dt*.5;
            if(nq<=0) {nq=0;nv=std::max(0.,nv);}
            if(nq>=limit[a]) {nq=limit[a];nv=std::min(0.,nv);}
            q[a]=nq;v[a]=nv;
            auto target=int32_t(limitar(std::lround(q[a]*ppm[a]),0L,long(Recorrido::maxPulsos(a))));
            if(a==2) target=-target;
            delta[a]=target-pos[a];pos[a]=target;
        }
        return delta;
    }
};
