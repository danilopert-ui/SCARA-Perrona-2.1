#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <math.h>
#include <stdint.h>
#include <esp_system.h>
#include "permiso_fisico.hpp"
#include "config_recorrido.hpp"
#include "regla_auto.hpp"
#include "regla_auto_467.hpp"
#include "smooth_core.hpp"
#include "auto_j2_468.hpp"
#include "config_auto.hpp"
#include "recuperacion_nc.hpp"

#include "comision_arranque.hpp"
#include "mantenimiento_local.hpp"
// 39: autorizacion de comision manual limitada por arranque y sesion.
// RECONOCER_BROWNOUT_TRAS_INSPECCION
// PCB PERRONA 2.1 - HARU EDITION
// Base 30D.1 recuperada; HOME de proximidad y DDA local.
// No usar como sistema de seguridad ni con piezas suspendidas.

// 1. RED Y HARDWARE -------------------------------------------
#include "secretos.h"  // SSID y PASSWORD del punto de acceso (no se sube; ver secretos_ejemplo.h)
constexpr uint8_t STEP[] = {4, 6, 17};
constexpr uint8_t DIR[] = {5, 7, 18};
constexpr uint8_t LIMIT[] = {11, 10, 9};
constexpr uint8_t ENABLE = 8, MAGNET = 14;
constexpr int8_t SENTIDO_HOME[] = {-1, -1, +1};
const char* NOMBRES[] = {"J1", "J2", "Z"};
// VREF fisico (no ajustable por software): X/Y 0.49 V, A 0.75 V.

// 2. REFERENCIAS MECANICAS HISTORICAS ---------------------------
// Se conservan, pero NO se usan para interpretar el cero de homing.
namespace Mecanica {
    constexpr float L1_MM = 260.0f;
    constexpr float L2_MM = 185.0f;
    constexpr float RECORRIDO_J1_GRADOS = 320.0f;
    constexpr float RECORRIDO_J2_GRADOS = 320.0f;
    constexpr float RECORRIDO_Z_MM = 250.0f;
    constexpr uint16_t PASOS_MOTOR_VUELTA = 200;
    // Orden: motriz, conducida intermedia, motriz intermedia, salida.
    constexpr uint16_t DIENTES_J1[] = {16, 23, 80, 110};
    constexpr uint16_t DIENTES_J2[] = {20, 23, 80, 92};
    constexpr float REDUCCION_J1 = (23.0f / 16) * (110.0f / 80);
    constexpr float REDUCCION_J2 = (23.0f / 20) * (92.0f / 80);
    constexpr uint16_t ANGULOS[] = {0, 90, 180, 270};
    constexpr uint16_t CAL_J1[] = {0, 1138, 2403, 3560};
    constexpr uint16_t CAL_J2[] = {0, 798, 1695, 2502};
    constexpr float PULSOS_Z_MM = 100.0f;
    // Offset geometrico aproximado del gemelo anterior, no offset de homing.
    constexpr float OFFSET_J2_GRADOS = -145.0f;
    // El avance por vuelta del husillo T8 no esta confirmado.
}

// 2A. COORDENADAS LOCALES Y LIMITES PROVISIONALES -----------------
// No confundir 0 local (NC liberado) con 0 geometrico del gemelo.
// J1/J2: positivos al alejarse del NC. Z: distancia ABAJO del HOME,
// positiva en la interfaz, negativa en el contador fisico de pulsos.
// La calibracion historica se aplica solo como aproximacion del primer
// tramo (0-90 grados), no como calibracion absoluta del nuevo cero.
// Unidades de entrada: centesimas de grado o de mm (enteros).
constexpr const uint32_t (&MAX_CENTESIMAS)[3] = Recorrido::CENTI; // unica fuente de limites
// Maximo por fase AUTO: recorrido configurado, nunca fuera de sus limites.
constexpr uint32_t MAX_DELTA_PULSOS[] = {uint32_t(Recorrido::maxPulsos(0)),uint32_t(Recorrido::maxPulsos(1)),uint32_t(Recorrido::maxPulsos(2))};
constexpr int32_t VENTANA_JOG[] = {200,200,2000}; // antes de referenciar
constexpr uint16_t MAX_HZ_ABS = 400, HZ_INICIAL_ABS = 200;
constexpr uint16_t RAMPA_ABS = 30;

int32_t destinoLocal(uint8_t a, uint32_t centesimas) {
    // Redondeo a pulso entero. Z: 100 pulsos/mm = 1 pulso/centesima.
    if (a==2) return -int32_t(centesimas);
    const uint32_t p90 = a==0 ? Mecanica::CAL_J1[1] : Mecanica::CAL_J2[1];
    uint32_t redondeado=(centesimas*p90+4500)/9000;
    uint32_t tope=Recorrido::maxPulsos(a); // redondear hacia dentro en el limite
    return int32_t(redondeado>tope?tope:redondeado);
}
float unidadLocal(uint8_t a,int32_t pulsos) {
    if(a==2) return -pulsos/Mecanica::PULSOS_Z_MM;
    return 90.0f*pulsos/(a==0?Mecanica::CAL_J1[1]:Mecanica::CAL_J2[1]);
}
bool dentroLocal(uint8_t a,int32_t p) {
    int32_t extremo=destinoLocal(a,MAX_CENTESIMAS[a]);
    return a==2 ? (p<=0 && p>=extremo) : (p>=0 && p<=extremo);
}
uint32_t magnitudLocal(int32_t p) { return p<0 ? uint32_t(-int64_t(p)):uint32_t(p); }
// Una orden representa una fase completa: el operador valida el barrido.
bool tramoPermitido(uint8_t a,int32_t actual,int32_t destino) {
    if(a>=3 || !dentroLocal(a,actual) || !dentroLocal(a,destino))return false;
    return magnitudLocal(destino-actual)<=MAX_DELTA_PULSOS[a];
}
uint8_t ddaLocal(const uint32_t pasos[3],uint32_t total,uint32_t error[3]) {
    uint8_t mascara=0;
    for(uint8_t a=0;a<3;a++) {
        error[a]+=pasos[a];
        if(error[a]>=total){ error[a]-=total; mascara|=1U<<a; }
    }
    return mascara;
}
uint16_t hzLocal(uint32_t i,uint32_t total,uint16_t maxHz) {
    const uint16_t inicial=maxHz<200?maxHz/2:200;
    uint32_t d=i<total-1-i?i:total-1-i;
    uint32_t r=(total-1)/2; if(r>RAMPA_ABS)r=RAMPA_ABS;
    if(!r) return inicial;
    if(d>=r) return maxHz;
    return uint16_t(sqrtf(float(inicial)*inicial+
        float(int32_t(maxHz)*maxHz-int32_t(inicial)*inicial)*d/r));
}

// 3. PARAMETROS DEL HOMING DE PROXIMIDAD -------------------------
// Maximo por fase; no es el recorrido mecanico completo.
// J1/J2: empezar a unos 2-5 grados del final; Z: unos 2-5 mm.
constexpr uint16_t BUSQUEDA[] = {4046, 2801, 25000};
constexpr uint16_t RETROCESO[] = {80, 80, 250};
constexpr uint16_t HOLGURA[] = {12, 40, 50};
constexpr uint16_t HZ_RAPIDA[] = {300, 300, 400};
constexpr uint16_t HZ_LENTA[] = {200, 200, 200};
constexpr uint16_t JOG_PULSOS[] = {20, 20, 200};
constexpr uint32_t WATCHDOG_MS = 2500;
constexpr uint32_t TIEMPO_HOME_MS = 150000;
constexpr uint32_t ESTABLE_MS = 20, ESPERA_CONTACTO_MS = 150;
constexpr float TEMP_CORTE = 75.0f;

// 4. ESTADO COMPARTIDO -----------------------------------------
WebServer server(80);
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
enum Fase : uint8_t { REPOSO, PENDIENTE, HOMING, CONTINUO };
constexpr uint32_t CONSIGNA_MS = 450;
struct Estado {
    Fase fase = REPOSO;
    bool armado = false, hold = false, habilitar = false, liberar = false;
    bool conectado = false, termico = false, tempValida = false;
    bool esJog = false, esSec = false, esAbs = false; int8_t dirJog = 1;
    int32_t destino[3] = {0,0,0};
    // Estado de consigna continuo, protegido por mux.
    bool esVel = false, velNeutral = false;
    bool imanSolicitado = false, imanActivo = false, imanTraslado = false;
    uint32_t imanInicio = 0; // ensayo estacionario, nunca renovado por latidos
    bool esRec = false, ncRetiroBloqueado = false; // Retirada NC, no HOME
    // NC recuperable: conserva sesion y contadores; no certifica posicion.
    uint8_t ncPausa = 0;
    bool ncRevision = false;
    uint32_t ncCerradoDesde = 0;
    int16_t velObjetivo[3] = {0,0,0};
    uint32_t velTiempo = 0, velSec = 0;
    uint8_t limites = 7, eje = 0;
    uint32_t latido = 0, gen = 0, inicio = 0, pulsos = 0, ms = 0;
    uint32_t sesionControl = 0; // Solo un controlador, no se publica en GET /status.
    uint32_t contacto1 = 0, contacto2 = 0, retro1 = 0, retro2 = 0;
    int32_t pos[3] = {0,0,0}, disparo1 = 0, disparo2 = 0;
    bool home[3] = {false,false,false};
    float temp = 0, maxTemp = -100;
    const char* msg = "SIN ARMAR";
    // Captura inmutable hasta un nuevo armado explicito. Punteros a literales.
    const char* primerFallo = "NINGUNO";
    const char* faseFallo = "NINGUNA";
    uint32_t falloMs = 0, falloEdad = 0;
    uint8_t falloNC = 0, falloEje = 0;
    bool falloWifi = false;
};
Estado s;
bool listo = false;

Estado copia() {
    portENTER_CRITICAL(&mux);
    Estado e = s;
    portEXIT_CRITICAL(&mux);
    return e;
}
uint8_t leerLimites() {
    uint8_t m = 0;
    for (uint8_t i=0;i<3;i++) if (digitalRead(LIMIT[i]) == HIGH) m |= 1U<<i;
    return m;
}
void salidaBaja(uint8_t p) {
    digitalWrite(p,LOW); pinMode(p,OUTPUT); digitalWrite(p,LOW);
}
// Con mux adquirido. Solo la tarea de control cambia ENABLE durante operacion.
void cancelarLocked(const char* motivo, bool liberar = false) {
    if (s.armado && s.primerFallo[0]=='N') {
        // NINGUNO es el unico estado sin diagnostico. No sobreescribir con STOP.
        if (strcmp(s.primerFallo,"NINGUNO")==0) {
            s.primerFallo=motivo; s.faseFallo=s.msg;
            s.falloMs=millis(); s.falloEdad=uint32_t(s.falloMs-s.latido);
            s.falloNC=leerLimites(); s.falloEje=s.eje; s.falloWifi=s.conectado;
        }
    }
    if (s.armado || s.fase == PENDIENTE) ++s.gen;
    // Una parada brusca puede perder pasos: invalidar durante cualquier orden.
    if(s.fase != REPOSO || s.ncPausa) for(bool &h:s.home) h=false;
    s.ncPausa=0;
    // Una retirada fallida no se repite en el mismo arranque.
    if(s.esRec) s.ncRetiroBloqueado = true;
    s.esRec = false;
    s.armado = false; s.habilitar = false; s.imanSolicitado=false; s.imanTraslado=false;
    s.sesionControl = 0; // Invalidar permiso; no rearmar ni reanudar automaticamente.
    s.esVel = false; s.velNeutral = false; s.velSec = 0;
    for (auto &v : s.velObjetivo) v = 0;
    if (s.fase == PENDIENTE) s.fase = REPOSO;
    if (liberar) {
        s.liberar = true;
        for (bool &h : s.home) h = false;
    }
    s.msg = motivo;
}
bool vigenteLocked(uint32_t ahora) {
    return s.conectado && s.sesionControl != 0 && uint32_t(ahora-s.latido) < WATCHDOG_MS;
}

// Pausa NC separada de STOP, watchdog y brownout. Solo contacto unico,
// con HOME previo, sin homing ni iman. El ejecutor abandona su orden
// por cambio de generacion; no se autoriza una nueva hasta REPOSO.
bool pausaNCLocked(uint8_t lim) {
    if(!s.armado || !s.hold || s.termico || !s.tempValida || s.liberar ||
       !vigenteLocked(millis()) || s.esRec || s.imanActivo || s.imanSolicitado ||
       !s.home[0] || !s.home[1] || !s.home[2]) return false;
    if(s.ncPausa) return !(lim & ~s.ncPausa);
    if(s.esVel && uint32_t(millis()-s.velTiempo)>=CONSIGNA_MS) return false;
    if(lim!=1 && lim!=2 && lim!=4) return false;
    if(s.fase!=REPOSO && !s.esVel && !s.esAbs) return false;
    s.ncPausa=lim; s.ncRevision=true; s.ncCerradoDesde=millis();
    ++s.gen; s.esVel=false; s.velNeutral=false;
    for(auto &v:s.velObjetivo) v=0;
    if(s.fase==PENDIENTE) s.fase=REPOSO;
    s.msg="PAUSA NC - RETIRADA CONFIRMADA";
    return true;
}

// 5. SUPERVISION Y EXCEPCION DEL CONTACTO BUSCADO ----------------
// Solo durante HOMING se permite que el NC del eje seleccionado abra.
// Los otros dos finales siempre provocan parada. Un NC abierto al inicio
// impide armar: no se puede distinguir interruptor pulsado de cable roto.
uint8_t otrosLimitesLocked(uint8_t lim) {
    return ((s.esRec && (s.fase==PENDIENTE || s.fase==HOMING)) ||
        (s.fase==HOMING && !s.esJog && !s.esAbs)) ? (lim & ~(1U<<s.eje)) : lim;
}
// Con mutex adquirido. Nunca aceptar desplazamiento con un ensayo estacionario.
bool imanCompatibleMovimientoLocked(uint32_t ahora) {
    return (!s.imanSolicitado&&!s.imanActivo) ||
        (s.imanTraslado && s.imanSolicitado && s.imanActivo &&
         trasladoImanVigente(ahora,s.imanInicio));
}
void supervisar() {
    static uint32_t ultima = 0;
    static bool primera = true;
    uint32_t ahora = millis();
    bool medir = primera || uint32_t(ahora-ultima)>=100;
    float t = 0;
    if (medir) { t=temperatureRead(); ultima=ahora; primera=false; }
    uint8_t lim=leerLimites();
    portENTER_CRITICAL(&mux);
    ahora=millis(); s.limites=lim;
    if (medir) {
        s.temp=t; s.tempValida=isfinite(t);
        if (s.tempValida && t>s.maxTemp) s.maxTemp=t;
        if (!s.tempValida || t>=TEMP_CORTE) s.termico=true;
    }
    if (s.termico) cancelarLocked("CORTE TERMICO - SIN SUJECION",true);
    else if (s.armado && !vigenteLocked(ahora)) cancelarLocked("WATCHDOG - REARMAR");
    else if (s.armado && s.esRec && (uint32_t(ahora-s.latido)>=RecuperacionNC::VIGENCIA_MS ||
             (s.fase==PENDIENTE && !RecuperacionNC::unico(lim,s.eje)) ||
             (s.fase==HOMING && uint32_t(ahora-s.inicio)>=RecuperacionNC::MAX_TIEMPO_MS)))
        cancelarLocked("RETIRADA NC INTERRUMPIDA - INSPECCION");
    else if (s.armado && s.esVel && s.fase != REPOSO &&
             uint32_t(ahora-s.velTiempo) >= CONSIGNA_MS)
        cancelarLocked("CONSIGNA VENCIDA - REARMAR");
    else if (s.armado && otrosLimitesLocked(lim)) {
        if(!pausaNCLocked(lim)) {
            for (uint8_t i=0;i<3;i++) if (lim&(1U<<i)) s.home[i]=false;
            cancelarLocked("FINAL NC NO ESPERADO - REARMAR");
        }
    }
    if(lim) s.ncCerradoDesde=ahora;
    // La pausa no expira como HOME; conserva el watchdog de la sesion.
    if(s.armado && !s.ncPausa && s.fase==HOMING && uint32_t(ahora-s.inicio)>=(s.esAbs?Auto43::MAX_FASE_MS:TIEMPO_HOME_MS))
        cancelarLocked(s.esAbs?"TIEMPO AUTO AGOTADO":"TIEMPO DE HOMING AGOTADO");

    if (!s.armado) for(uint8_t a=0;a<3;a++) if(lim&(1U<<a))s.home[a]=false;
    if (s.liberar) {
        digitalWrite(ENABLE,LOW); s.hold=false; s.liberar=false;
        for (bool &h : s.home) h=false;
    }
    if (PERMITIR_MOVIMIENTO_FISICO && s.habilitar && s.armado && !s.termico && !lim) {
        digitalWrite(ENABLE,HIGH); s.hold=true; s.habilitar=false;
    }
    // HARU 43: ensayo sin pieza. El plazo no se renueva con latidos.
    const bool faseIman=s.fase==REPOSO || (s.imanTraslado && (s.esVel || s.esAbs) && !s.esRec);
    const bool plazoVigente=s.imanTraslado?trasladoImanVigente(ahora,s.imanInicio):ensayoImanVigente(ahora,s.imanInicio);
    if(s.imanSolicitado && s.imanTraslado && !plazoVigente)
        cancelarLocked("IMAN PLAZO AGOTADO - REARMAR");
    s.imanActivo = PERMITIR_MOVIMIENTO_FISICO && PERMITIR_IMAN && faseIman &&
        plazoVigente && s.imanSolicitado && s.armado && s.hold && s.tempValida && !s.termico &&
        !s.liberar && !s.ncPausa && !s.ncRevision && vigenteLocked(ahora) && !lim && s.home[0] && s.home[1] && s.home[2];
    if(!s.imanActivo) {
        if(s.imanSolicitado && s.imanTraslado) cancelarLocked("IMAN: PERMISO PERDIDO");
        s.imanSolicitado=false;s.imanTraslado=false;
    }
    digitalWrite(MAGNET,s.imanActivo?HIGH:LOW);
    portEXIT_CRITICAL(&mux);
}
bool vigenteMovimientoLocked(uint8_t a,uint32_t g) {
    const uint8_t lim=leerLimites();
    if(s.esAbs && !s.esRec && lim) pausaNCLocked(lim);
    return PERMITIR_MOVIMIENTO_FISICO && s.armado && s.hold && !s.termico && !s.liberar &&
        s.fase==HOMING && s.eje==a && s.gen==g && vigenteLocked(millis()) &&
        ((!s.imanSolicitado&&!s.imanActivo)||(s.esAbs&&imanCompatibleMovimientoLocked(millis()))) &&
        uint32_t(millis()-s.inicio)<(s.esAbs?Auto43::MAX_FASE_MS:TIEMPO_HOME_MS) && !otrosLimitesLocked(lim) &&
        (!s.esRec || (uint32_t(millis()-s.latido)<RecuperacionNC::VIGENCIA_MS &&
                       uint32_t(millis()-s.inicio)<RecuperacionNC::MAX_TIEMPO_MS));
}
bool vigenteMovimiento(uint8_t a,uint32_t g) {
    supervisar();
    portENTER_CRITICAL(&mux);
    bool ok=vigenteMovimientoLocked(a,g);
    portEXIT_CRITICAL(&mux);
    return ok;
}
void mensaje(const char* m,uint32_t g) {
    portENTER_CRITICAL(&mux);
    if (s.gen==g && s.armado) s.msg=m;
    portEXIT_CRITICAL(&mux);
}
void fallo(const char* m,uint32_t g) {
    portENTER_CRITICAL(&mux);
    if (s.gen==g && s.armado) cancelarLocked(m);
    portEXIT_CRITICAL(&mux);
}

// 6. PULSOS Y LECTURA ESTABLE -----------------------------------
// Cada flanco vuelve a comprobar la direccion y el estado del NC.
// Aproximacion: solo pulsar si NC cerrado. Retirada: solo mientras abierto.
// Holgura: solo si cerrado, siempre alejandose del interruptor.
enum Regla : uint8_t { HACIA_CERRADO, ALEJAR_ABIERTO, ALEJAR_CERRADO, JOG_CERRADO };
enum Resultado : uint8_t { PULSO, CONTACTO_CAMBIO, CANCELADO };
bool abierto(uint8_t a) { return digitalRead(LIMIT[a])==HIGH; }
Resultado pulso(uint8_t a,uint32_t g,int8_t dir,uint16_t hz,Regla regla) {
    if (!vigenteMovimiento(a,g)) return CANCELADO;
    portENTER_CRITICAL(&mux);
    bool ok=vigenteMovimientoLocked(a,g);
    bool estadoNC=abierto(a);
    bool sentidoOK=regla==JOG_CERRADO ? (s.esJog && dir==s.dirJog) :
        (!s.esJog && (regla==HACIA_CERRADO ? dir==SENTIDO_HOME[a] : dir==-SENTIDO_HOME[a]));
    bool contactoOK=regla==ALEJAR_ABIERTO ? estadoNC : !estadoNC;
    if(s.esRec && estadoNC) sentidoOK = sentidoOK && regla==ALEJAR_ABIERTO &&
        RecuperacionNC::pulsoPermitido(leerLimites(),a,dir,s.pulsos,millis()-s.latido,millis()-s.inicio);
    // Retirada con referencia: no ampliar la ventana fisica calibrada.
    if(s.esRec && s.ncPausa && !dentroLocal(a,s.pos[a]+dir)) ok=false;
    if (ok && sentidoOK && contactoOK) {
        digitalWrite(STEP[a],HIGH);
        ++s.pulsos; s.pos[a]+=dir;
    }
    portEXIT_CRITICAL(&mux);
    if (!ok || !sentidoOK) return CANCELADO;
    if (!contactoOK) return CONTACTO_CAMBIO;
    delayMicroseconds(5); digitalWrite(STEP[a],LOW);
    delayMicroseconds(1000000UL/hz-5);
    return PULSO;
}
void direccion(uint8_t a,int8_t dir) {
    digitalWrite(DIR[a],dir>0?HIGH:LOW); delayMicroseconds(10);
}
// Si hay rebote se espera sin generar pulsos. Si no estabiliza, se cancela.
bool estable(uint8_t a,uint32_t g,bool esperado) {
    uint32_t inicio=millis(), desde=inicio;
    while (uint32_t(millis()-inicio)<ESPERA_CONTACTO_MS) {
        if (!vigenteMovimiento(a,g)) return false;
        if (abierto(a)!=esperado) desde=millis();
        else if (uint32_t(millis()-desde)>=ESTABLE_MS) return true;
        vTaskDelay(1);
    }
    fallo("CONTACTO NC INESTABLE - REVISAR",g); return false;
}

// 7. FASES DE HOMING ---------------------------------------------
// La apertura detiene pulsos incluso antes de confirmar el rebote.
bool buscar(uint8_t a,uint32_t g,uint16_t maximo,uint16_t hz,uint32_t &n) {
    n=0; direccion(a,SENTIDO_HOME[a]);
    while (n<maximo) {
        Resultado r=pulso(a,g,SENTIDO_HOME[a],hz,HACIA_CERRADO);
        if (r==CANCELADO) return false;
        if (r==CONTACTO_CAMBIO) return estable(a,g,true);
        ++n;
        if ((n&7)==0) vTaskDelay(1);
    }
    if (abierto(a)) return estable(a,g,true);
    fallo("NO SE ENCONTRO EL FINAL - LIMITE DE PULSOS",g); return false;
}
bool retirar(uint8_t a,uint32_t g,uint32_t &n) {
    n=0; direccion(a,-SENTIDO_HOME[a]);
    while (n<RETROCESO[a]) {
        Resultado r=pulso(a,g,-SENTIDO_HOME[a],HZ_LENTA[a],ALEJAR_ABIERTO);
        if (r==CANCELADO) return false;
        if (r==CONTACTO_CAMBIO) break;
        ++n;
        if ((n&7)==0) vTaskDelay(1);
    }
    if (abierto(a)) { fallo("NC NO CIERRA AL RETROCEDER - REVISAR CABLE",g); return false; }
    if (!estable(a,g,false)) return false;
    // Separacion adicional fija. Si abre de nuevo, parar.
    for (uint16_t i=0;i<HOLGURA[a];i++) {
        Resultado r=pulso(a,g,-SENTIDO_HOME[a],HZ_LENTA[a],ALEJAR_CERRADO);
        if (r!=PULSO) {
            if (r==CONTACTO_CAMBIO) fallo("NC REABIERTO DURANTE HOLGURA",g);
            return false;
        }
        if ((i&7)==7) vTaskDelay(1);
    }
    return estable(a,g,false);
}
bool ejecutarHome(uint8_t a,uint32_t g) {
    uint32_t n=0;
    if (!estable(a,g,false)) return false;
    mensaje("1/4 - PRIMERA APROXIMACION",g);
    if (!buscar(a,g,BUSQUEDA[a],HZ_RAPIDA[a],n)) return false;
    portENTER_CRITICAL(&mux); s.contacto1=n; s.disparo1=s.pos[a]; portEXIT_CRITICAL(&mux);
    mensaje("2/4 - LIBERAR Y SEPARAR",g);
    if (!retirar(a,g,n)) return false;
    portENTER_CRITICAL(&mux); s.retro1=n; portEXIT_CRITICAL(&mux);
    // Segunda busqueda limitada a retirada real + margen pequeno.
    uint16_t max2=uint16_t(n+HOLGURA[a]+(a==2?30:12));
    mensaje("3/4 - SEGUNDA APROXIMACION LENTA",g);
    if (!buscar(a,g,max2,HZ_LENTA[a],n)) return false;
    portENTER_CRITICAL(&mux); s.contacto2=n; s.disparo2=s.pos[a]; portEXIT_CRITICAL(&mux);
    mensaje("4/4 - LIBERAR Y ESTABLECER REFERENCIA",g);
    if (!retirar(a,g,n)) return false;
    portENTER_CRITICAL(&mux); s.retro2=n; portEXIT_CRITICAL(&mux);
    return vigenteMovimiento(a,g) && !abierto(a);
}

// 7A. JOG DE POSICIONAMIENTO, SIN EXCEPCION DE FINALES NC
// Incrementos pequenos por orden manual; no hay repeticion automatica.
// Si se abre cualquier NC, no se puede recuperar por jog en esta version.
bool ejecutarJog(uint8_t a,uint32_t g,int8_t dir) {
    direccion(a,dir);
    mensaje("JOG DE APROXIMACION MANUAL",g);
    for (uint16_t i=0;i<JOG_PULSOS[a];i++) {
        if (pulso(a,g,dir,HZ_RAPIDA[a],JOG_CERRADO)!=PULSO) return false;
        if ((i&7)==7) vTaskDelay(1);
    }
    return vigenteMovimiento(a,g) && !leerLimites();
}

// 8. MOVIMIENTO ABSOLUTO LOCAL CON INTERPOLACION DDA -------------
// Solo se admite con los tres HOME validos y dentro de la ventana.
// Cada tick puede emitir pulsos simultaneos en varios ejes.
// 46.8: espera relativa al ultimo flanco real. No recuperar tiempo atrasado.
static bool esperarJ2Auto468(uint32_t g,uint32_t desde,uint32_t intervalo) {
    if(!intervalo)return false;
    for (;;) {
        if(!vigenteMovimiento(0,g))return false;
        uint32_t transcurrido=uint32_t(micros()-desde);
        if(transcurrido>=intervalo)return true;
        uint32_t falta=intervalo-transcurrido;
        if(falta>portTICK_PERIOD_MS*1000UL+500UL)vTaskDelay(1);
        else delayMicroseconds(falta>500?500:falta);
    }
}
bool ejecutarAbsoluto(uint32_t g) {
    Estado e=copia(); int32_t delta[3]; uint32_t pasos[3],error[3]={0,0,0};
    // Antes de configurar DIR o emitir STEP, validar el tramo completo.
    if(!grupoAuto467(e.pos,e.destino)) {
        fallo("AUTO: J2 EXCLUSIVO - TRAMO MIXTO",g);
        return false;
    }
    uint32_t total=0;
    for(uint8_t a=0;a<3;a++) {
        if(!e.home[a]||!tramoPermitido(a,e.pos[a],e.destino[a]))return false;
        delta[a]=e.destino[a]-e.pos[a]; pasos[a]=magnitudLocal(delta[a]);
        if(pasos[a]>total)total=pasos[a];
        if(delta[a])direccion(a,delta[a]>0?1:-1);
    }
    // Limites AUTO 44: 20 grados/s nominales en J1/J2 y 4 mm/s en Z.
    // Ajustar frecuencia comun segun proporcion de pasos de cada eje.
    const auto& caps=Auto43::HZ_EJE;
    uint16_t maxHz=400;
    for(uint8_t a=0;a<3;++a) if(pasos[a]) {
        uint32_t cap=uint32_t(caps[a])*total/pasos[a];
        if(cap<maxHz)maxHz=uint16_t(cap);
    }
    // J2 exclusivo: leer la misma configuracion que joystick, no HZ_EJE[1].
    const bool j2Solo=pasos[1]!=0 && !pasos[0] && !pasos[2];
    const SmoothCore ajustes;
    const PerfilJ2Auto468 perfil(pasos[1],ajustes.maxSpeed[1]*ajustes.ppm[1],
                                 ajustes.accel[1]*ajustes.ppm[1]);
    if(j2Solo && (!perfil.valido() || perfil.tTotal*1000.>=Auto43::MAX_FASE_MS)) {
        fallo("AUTO J2: PERFIL INVALIDO",g); return false;
    }
    mensaje("MOVIMIENTO ABSOLUTO LOCAL DDA",g);
    uint32_t relojJ2=micros();
    for(uint32_t i=0;i<total;i++) {
        if(j2Solo) {
            const uint32_t intervalo=perfil.intervalo(i?double(i)-.5:0.,double(i)+.5,i!=0);
            if(!esperarJ2Auto468(g,relojJ2,intervalo))return false;
        }
        if(!vigenteMovimiento(0,g))return false;
        uint8_t mask=ddaLocal(pasos,total,error);
        portENTER_CRITICAL(&mux);
        bool ok=vigenteMovimientoLocked(0,g)&&s.esAbs&&mascaraAuto467(mask);
        const uint8_t ncPulso=leerLimites();
        if(ncPulso){pausaNCLocked(ncPulso);ok=false;}
        for(uint8_t a=0;a<3;a++)if(!s.home[a]||
            ((mask&(1U<<a))&&!dentroLocal(a,s.pos[a]+(delta[a]>0?1:-1))))ok=false;
        if(ok)for(uint8_t a=0;a<3;a++)if(mask&(1U<<a)){
            digitalWrite(STEP[a],HIGH); s.pos[a]+=delta[a]>0?1:-1; ++s.pulsos;
        }
        portEXIT_CRITICAL(&mux);
        if(!ok)return false;
        if(j2Solo)relojJ2=micros(); // nunca adelantar el siguiente flanco
        delayMicroseconds(5);
        for(uint8_t a=0;a<3;a++)if(mask&(1U<<a))digitalWrite(STEP[a],LOW);
        if(j2Solo)continue; // no aplicar la rampa DDA antigua a J2
        // Ceder CPU durante la espera larga sin acumular pulsos atrasados.
        // El periodo de STEP se mide desde el inicio de la espera baja.
        const uint32_t espera=1000000UL/hzLocal(i,total,maxHz)-5;
        const uint32_t desde=micros();
        for (;;) {
            const uint32_t transcurrido=uint32_t(micros()-desde);
            if(transcurrido>=espera)break;
            const uint32_t falta=espera-transcurrido;
            if(falta>2000)vTaskDelay(1);
            else {delayMicroseconds(falta);break;}
        }
    }
    if(j2Solo && !esperarJ2Auto468(g,relojJ2,
        perfil.intervalo(double(total)-.5,double(total),false)))return false;
    return vigenteMovimiento(0,g);
}


// 8A. TAREA DE CONTROL (UNICO PROPIETARIO DE LAS SALIDAS) --------
// La secuencia NO busca toda la carrera. Deben estar los tres ejes cerca
// de sus NC y el operador debe confirmar que el camino esta libre.
#include "movimiento_continuo.hpp"
#include "retirada_manual.hpp"

// Finalizacion de retirada: conservar referencia estimada solo si hubo pausa NC valida.
// Requiere mux adquirido. Cualquier fallo conserva el bloqueo general.
void finalizarRetiradaLocked(uint8_t a,uint32_t g,bool ok) {
    if(ok && vigenteMovimientoLocked(a,g) && s.esRec && !leerLimites()) {
        s.esRec=false; ++s.gen; s.velNeutral=false;
        if(s.ncPausa) {
            s.ncPausa=0;
            s.msg="NC LIBERADO - CENTRAR STICKS - REVISAR HOME PARA AUTO";
        } else {
            s.armado=false; s.sesionControl=0;
            for(bool &h:s.home)h=false;
            s.msg="NC LIBERADO - NUEVO HOME REQUERIDO";
        }
    } else if(s.esRec) cancelarLocked("RETIRADA NC INCOMPLETA - INSPECCION");
    s.fase=REPOSO;
}

void tareaControl(void*) {
    for (;;) {
        supervisar();
        uint8_t a=0; uint32_t g=0; bool ejecutar=false,jog=false,sec=false,abs=false,vel=false,rec=false; int8_t dir=1;
        portENTER_CRITICAL(&mux);
        if(s.fase==PENDIENTE&&s.armado&&s.hold&&!s.termico&&
           (s.esRec?RecuperacionNC::unico(leerLimites(),s.eje):!leerLimites())){
            a=s.eje;g=s.gen;jog=s.esJog;sec=s.esSec;abs=s.esAbs;dir=s.dirJog;vel=s.esVel;rec=s.esRec;
            s.fase=vel?CONTINUO:HOMING;s.inicio=millis();ejecutar=true;
        }
        portEXIT_CRITICAL(&mux);
        if(!ejecutar){vTaskDelay(1);continue;}
        if (rec) {
            const bool ok = ejecutarRetiradaNC(a,g);
            for(uint8_t i=0;i<3;++i) digitalWrite(STEP[i],LOW);
            supervisar();
            portENTER_CRITICAL(&mux);
            finalizarRetiradaLocked(a,g,ok);
            portEXIT_CRITICAL(&mux);
            vTaskDelay(1); continue;
        }
        if (vel) {
            bool completo = ejecutarContinuo(g);
            // Al frenar normalmente el adaptador ya establece REPOSO bajo mux.
            // Si falla, mantener la primera causa y descartar toda referencia.
            if (!completo) {
                for (uint8_t i=0;i<3;i++) digitalWrite(STEP[i],LOW);
                supervisar();
                portENTER_CRITICAL(&mux);
                if (s.gen == g && s.armado) cancelarLocked("MOVIMIENTO CONTINUO INCOMPLETO");
                if(!s.ncPausa) for (bool &h : s.home) h=false;
                s.fase=REPOSO;
                portEXIT_CRITICAL(&mux);
            }
            vTaskDelay(1); continue;
        }
        bool ok=true;
        if(abs) ok=ejecutarAbsoluto(g);
        else if(jog)ok=ejecutarJog(a,g,dir);
        else {
            const uint8_t orden[]={2,0,1};
            for(uint8_t i=0;i<(sec?3:1);i++) {
                if(sec)a=orden[i];
                portENTER_CRITICAL(&mux);
                bool iniciar=s.gen==g&&s.armado&&s.hold&&!s.termico&&!leerLimites()&&vigenteLocked(millis());
                if(iniciar){s.eje=a;s.inicio=millis();s.home[a]=false;
                    s.pulsos=s.contacto1=s.contacto2=s.retro1=s.retro2=0;
                    s.disparo1=s.disparo2=0;}
                portEXIT_CRITICAL(&mux);
                if(!iniciar||!ejecutarHome(a,g)){ok=false;break;}
                portENTER_CRITICAL(&mux);
                ok=vigenteMovimientoLocked(a,g)&&!leerLimites();
                if(ok){s.pos[a]=0;s.home[a]=true;}
                portEXIT_CRITICAL(&mux);
                if(!ok)break;
            }
        }
        for(uint8_t i=0;i<3;i++)digitalWrite(STEP[i],LOW);
        supervisar();
        portENTER_CRITICAL(&mux);
        s.ms=millis()-s.inicio; // En secuencial: duracion del ultimo eje.
        if(ok&&vigenteMovimientoLocked(a,g)&&!leerLimites()){
            s.msg=abs?"DESTINO LOCAL COMPLETADO":jog?"JOG COMPLETADO - SIN HOME":sec?
                "HOME SECUENCIAL COMPLETADO - 3 EJES":"HOME INDIVIDUAL COMPLETADO";
            if(sec) s.ncRevision=false;
        }else{
            if(!s.ncPausa) for(bool &h:s.home)h=false;
            if(s.gen==g&&s.armado)cancelarLocked("ORDEN INCOMPLETA - REPETIR HOME");
        }
        s.fase=REPOSO;
        portEXIT_CRITICAL(&mux);
        vTaskDelay(1);
    }
}

// 9. COMUNICACION WEB Y VALIDACION -------------------------------
void responder(int c,const char* m) {
    server.sendHeader("Cache-Control","no-store"); server.send(c,"text/plain",m);
}
bool numero(const char* k,uint32_t maximo,uint32_t& v) {
    if (!server.hasArg(k)) return false;
    String t=server.arg(k); if (!t.length() || t.length()>10) return false;
    uint64_t x=0;
    for (unsigned i=0;i<t.length();i++) {
        if (t[i]<'0'||t[i]>'9') return false;
        x=x*10+(t[i]-'0');
    }
    if (x>maximo) return false;
    v=uint32_t(x); return true;
}
void statusWeb() {
    bool c=WiFi.softAPgetStationNum()>0;
    portENTER_CRITICAL(&mux);
    s.conectado=c; uint32_t ahora=millis();
    if (s.armado && !vigenteLocked(ahora)) cancelarLocked("WATCHDOG - REARMAR");
    s.limites=leerLimites();
    if(s.limites) pausaNCLocked(s.limites); // detener; nunca autorizar movimiento desde GET
    // GET /status nunca renueva el permiso de movimiento.
    bool controlVigente=vigenteLocked(ahora);
    uint32_t edad=controlVigente?uint32_t(ahora-s.latido):WATCHDOG_MS;
    Estado e=s; portEXIT_CRITICAL(&mux);
    String j="{\"msg\":\""; j+=e.msg; j+="\",\"g\":"; j+=String(e.gen);
    j+=",\"control\":"; j+=controlVigente?"true":"false";
    j+=",\"latidoEdadMs\":"; j+=String(edad);
    j+=",\"uptimeMs\":"; j+=String(millis());
    j+=",\"resetReason\":"; j+=String((int)esp_reset_reason());
    j+=",\"apiRev\":450,\"autoDryOnly\":true,\"magnetTestMs\":1000";
    j+=",\"rangeCenti\":[";
    for (int i=0;i<3;i++) { if(i)j+=","; j+=String(MAX_CENTESIMAS[i]); }
    j+="]";
    j+=",\"bootId\":"; j+=String(bootComision);
    j+=",\"commissionReason\":\""; j+=motivoComision; j+="\"";
    j+=",\"magnetReady\":"; j+=(PERMITIR_MOVIMIENTO_FISICO&&PERMITIR_IMAN&&!e.ncRevision)?"true":"false";
    j+=",\"autoReady\":"; j+=(PERMITIR_MOVIMIENTO_FISICO&&PERMITIR_AUTO&&!e.ncRevision)?"true":"false";
    j+=",\"magnet\":"; j+=e.imanActivo?"true":"false";
    j+=",\"magnetTravelMs\":"; j+=String(IMAN_TRASLADO_MS);
    j+=",\"magnetContinuous\":"; j+=IMAN_CONTINUO?"true":"false";
    j+=",\"magnetTravel\":"; j+=(e.imanActivo&&e.imanTraslado)?"true":"false";
    j+=",\"ncPausa\":"; j+=String(e.ncPausa);
    j+=",\"ncRevision\":"; j+=e.ncRevision?"true":"false";
    j+=",\"ncRetiro\":"; j+=e.esRec?"true":"false";
    j+=",\"ncRetiroBloqueado\":"; j+=e.ncRetiroBloqueado?"true":"false";
    j+=",\"physicalReady\":"; j+=PERMITIR_MOVIMIENTO_FISICO?"true":"false";
    j+=",\"velActive\":"; j+=e.esVel?"true":"false";
    j+=",\"primerFallo\":\""; j+=e.primerFallo; j+="\"";
    j+=",\"faseFallo\":\""; j+=e.faseFallo; j+="\"";
    j+=",\"falloMs\":"; j+=String(e.falloMs);
    j+=",\"falloEdad\":"; j+=String(e.falloEdad);
    j+=",\"falloNC\":"; j+=String(e.falloNC);
    j+=",\"falloEje\":"; j+=String(e.falloEje);
    j+=",\"falloWifi\":"; j+=e.falloWifi?"true":"false";
    j+=",\"arm\":"; j+=e.armado?"true":"false";
    j+=",\"hold\":"; j+=e.hold?"true":"false";
    j+=",\"busy\":"; j+=e.fase!=REPOSO?"true":"false";
    j+=",\"term\":"; j+=e.termico?"true":"false";
    j+=",\"valid\":"; j+=e.tempValida?"true":"false";
    j+=",\"lim\":"; j+=String(e.limites);
    j+=",\"eje\":"; j+=String(e.eje);
    j+=",\"n\":"; j+=String(e.pulsos);
    j+=",\"ms\":"; j+=String(e.ms);
    j+=",\"c1\":"; j+=String(e.contacto1);
    j+=",\"c2\":"; j+=String(e.contacto2);
    j+=",\"r1\":"; j+=String(e.retro1);
    j+=",\"r2\":"; j+=String(e.retro2);
    j+=",\"dif\":"; j+=String((long)(e.disparo2-e.disparo1));
    j+=",\"temp\":"; j+=e.tempValida?String(e.temp,1):String("null");
    j+=",\"maxTemp\":"; j+=String(e.maxTemp,1);
    j+=",\"home\":[";
    for (int i=0;i<3;i++) { if(i)j+=","; j+=e.home[i]?"true":"false"; }
    j+="],\"pos\":[";
    for (int i=0;i<3;i++) { if(i)j+=","; j+=String((long)e.pos[i]); }
    j+="],\"local\":[";
    for(int i=0;i<3;i++){if(i)j+=",";j+=e.home[i]?String(unidadLocal(i,e.pos[i]),3):String("null");}
    j+="]}"; server.sendHeader("Cache-Control","no-store"); server.send(200,"application/json",j);
}
void controlWeb() {
    // El cliente debe confirmar condiciones fisicas y el arranque observado.
    // No concede permisos por GET, al conectar Wi-Fi ni al recibir telemetria.
    uint32_t boot, confirmar;
    if (!numero("boot",UINT32_MAX,boot) || !numero("commission",1,confirmar)) {
        responder(400,"FALTA CONFIRMACION DE COMISION"); return;
    }
    if (!Comision::sesion(PERMITIR_MOVIMIENTO_FISICO,bootComision,boot,confirmar)) {
        responder(409,motivoComision); return;
    }
    bool c=WiFi.softAPgetStationNum()>0;
    uint32_t nueva=esp_random(); if (!nueva) nueva=1;
    portENTER_CRITICAL(&mux);
    uint32_t ahora=millis();
    s.conectado=c;
    const uint8_t nc=leerLimites();
    bool ok=c&&!s.armado&&s.fase==REPOSO&&!s.liberar&&!s.termico&&
        s.tempValida&&!s.ncRetiroBloqueado&&!vigenteLocked(ahora)&&
        (!nc || (s.hold && (nc==1 || nc==2 || nc==4)));
    if(ok){s.sesionControl=nueva;s.latido=ahora;}
    portEXIT_CRITICAL(&mux);
    if(!ok){responder(409,"Control ocupado o no disponible");return;}
    responder(200,String(nueva).c_str());
}
void latidoWeb(bool devolverEstado = false) {
    uint32_t id;
    if(!numero("sid",UINT32_MAX,id)||!id){responder(400,"Sesion invalida");return;}
    bool c=WiFi.softAPgetStationNum()>0;
    portENTER_CRITICAL(&mux);
    uint32_t ahora=millis();
    s.conectado=c;
    bool ok=c&&id==s.sesionControl&&vigenteLocked(ahora)&&!s.termico&&!s.liberar;
    if(s.esRec && uint32_t(ahora-s.latido)>=RecuperacionNC::VIGENCIA_MS){
        cancelarLocked("LATIDO DE RETIRADA VENCIDO");ok=false;
    }
    if(ok)s.latido=ahora;
    else if(s.armado&&!vigenteLocked(ahora))cancelarLocked("WATCHDOG - REARMAR");
    portEXIT_CRITICAL(&mux);
    // La misma solicitud autenticada devuelve la telemetria, sin renovar dos veces.
    if(ok && devolverEstado) { statusWeb(); return; }
    if(ok){responder(200,"LATIDO OK");return;}
    Estado e=copia();
    String detalle="SESION VENCIDA O INVALIDA | causa="; detalle+=e.primerFallo;
    detalle+=" | estado=";detalle+=e.msg;
    detalle+=" | fase=";detalle+=e.faseFallo;
    detalle+=" | eje=";detalle+=String(e.falloEje);
    detalle+=" | NC=";detalle+=String(e.falloNC);
    detalle+=" | edad_ms=";detalle+=String(e.falloEdad);
    detalle+=" | wifi=";detalle+=e.falloWifi?"1":"0";
    responder(409,detalle.c_str());
}
void armWeb() {
    if (!PERMITIR_MOVIMIENTO_FISICO) { responder(409,"PUESTA EN MARCHA FISICA BLOQUEADA"); return; }
    uint32_t g,id; if(!numero("g",UINT32_MAX,g)||!numero("sid",UINT32_MAX,id)||!id){responder(400,"Token o sesion invalida");return;}
    bool c=WiFi.softAPgetStationNum()>0;
    portENTER_CRITICAL(&mux);
    bool ok=c&&vigenteLocked(millis())&&id==s.sesionControl&&g==s.gen&&!s.armado&&!s.termico&&s.tempValida&&
        !leerLimites()&&s.fase==REPOSO&&!s.liberar&&!s.ncRetiroBloqueado;
    if(ok){++s.gen;s.armado=true;s.habilitar=true;s.msg="ARMADO - SIN MOVIMIENTO";
        s.primerFallo="NINGUNO";s.faseFallo="NINGUNA";s.falloMs=s.falloEdad=0;
        s.falloNC=s.falloEje=0;s.falloWifi=false;}
    portEXIT_CRITICAL(&mux); responder(ok?200:409,ok?"ARMADO":"Revisar NC, temperatura y conexion");
}
void aceptarHomeOJog(bool jog) {
    if(!PERMITIR_MOVIMIENTO_FISICO){responder(409,"MOVIMIENTO BLOQUEADO");return;}
    uint32_t a,g,id,d=1;
    if(!numero("a",2,a)||!numero("g",UINT32_MAX,g)||!numero("sid",UINT32_MAX,id)||!id||(jog&&!numero("d",1,d))){responder(400,"Parametros invalidos");return;}
    bool c=WiFi.softAPgetStationNum()>0;
    portENTER_CRITICAL(&mux);
    bool ok=c&&vigenteLocked(millis())&&id==s.sesionControl&&g==s.gen&&s.armado&&s.hold&&!s.termico&&
        !leerLimites()&&!s.ncPausa&&s.fase==REPOSO&&!s.liberar&&!s.imanSolicitado&&!s.imanActivo;
    // Antes del home, JOG limitado por ventana relativa al arranque.
    int64_t siguiente=int64_t(s.pos[a])+(d?1:-1)*int32_t(JOG_PULSOS[a]);
    if(jog&&(s.home[a]||siguiente < -VENTANA_JOG[a]||siguiente>VENTANA_JOG[a]))ok=false;
    if(ok){
        ++s.gen; s.eje=a; s.velNeutral=false; s.home[a]=false; s.esJog=jog; s.esSec=false;s.esAbs=false; s.dirJog=d?1:-1;
        s.pulsos=s.ms=s.contacto1=s.contacto2=s.retro1=s.retro2=0;
        s.disparo1=s.disparo2=0;
        s.fase=PENDIENTE; s.msg=jog?"JOG ACEPTADO":"HOMING ACEPTADO";
    }
    portEXIT_CRITICAL(&mux); responder(ok?202:409,ok?"Orden aceptada":"Rechazado: revisar armado, NC o token");
}
// Orden absoluta o secuencial. No se encolan ordenes ni se reanudan.
void aceptarNueva(bool sec) {
    if(!PERMITIR_MOVIMIENTO_FISICO || (!sec && !PERMITIR_AUTO)) {
        responder(409,"MOVIMIENTO/AUTO BLOQUEADO");return;
    }
    uint32_t g,id, u[3]={0,0,0}, confirmacion=0, seco=0, altura=0, conIman=0;
    if(!numero("g",UINT32_MAX,g)||!numero("sid",UINT32_MAX,id)||!id||
       (sec&&!numero("confirm",1,confirmacion))||
       (!sec&&(!numero("dry",1,seco)||seco!=1||!numero("withMagnet",1,conIman)||!numero("altura",MAX_CENTESIMAS[2],altura)||
               !numero("j1",MAX_CENTESIMAS[0],u[0])||
               !numero("j2",MAX_CENTESIMAS[1],u[1])||
               !numero("z",MAX_CENTESIMAS[2],u[2])))){
        responder(400,"Parametros invalidos");return;
    }
    bool c=WiFi.softAPgetStationNum()>0;
    portENTER_CRITICAL(&mux);
    const uint8_t ncActual=leerLimites();
    if(ncActual) pausaNCLocked(ncActual);
    // Diagnostico de rechazo: mismas condiciones de seguridad que 30D.
    // Capturar los datos bajo el mutex; formatear fuera de la seccion critica.
    const char* motivo=nullptr;
    int8_t ejeRechazado=-1;
    int32_t actualRechazado=0, destinoRechazado=0;
    if(!c || !vigenteLocked(millis())) motivo="WATCHDOG / CONEXION NO VIGENTE";
    else if(id!=s.sesionControl) motivo="SESION DE CONTROL INVALIDA";
    else if(g!=s.gen) motivo="TOKEN ANTIGUO: espera estado actualizado";
    else if(s.termico) motivo="BLOQUEO TERMICO";
    else if(!s.armado || !s.hold || s.liberar) motivo="SISTEMA NO ARMADO O SIN SUJECION";
    else if(leerLimites() || s.ncPausa) motivo="FINAL NC ABIERTO / PAUSA NC";
    else if(!sec && s.ncRevision) motivo="REVISAR HOME ANTES DE AUTO";
    else if(s.fase!=REPOSO) motivo="MOVIMIENTO TODAVIA EN CURSO";
    else if((s.imanSolicitado||s.imanActivo) && (sec || !imanCompatibleMovimientoLocked(millis()))) motivo="ENSAYO IMAN: MOVIMIENTO BLOQUEADO";
    else if(!sec && bool(conIman)!=s.imanActivo) motivo="AUTO: ESTADO IMAN NO COINCIDE";
    else if(sec && confirmacion!=1) motivo="FALTA CONFIRMAR PROXIMIDAD PARA HOME";
    else if(!sec) for(uint8_t a=0;a<3;a++) {
        if(!s.home[a]) { motivo="EJE SIN HOME"; ejeRechazado=a; break; }
        if(!tramoPermitido(a,s.pos[a],destinoLocal(a,u[a]))) {
            motivo="TRAMO O LIMITE EXCEDIDO"; ejeRechazado=a;
            actualRechazado=s.pos[a]; destinoRechazado=destinoLocal(a,u[a]); break;
        }
    }
    // Validacion de la orden ABS bajo el mismo mutex que la posicion.
    // El homing secuencial conserva su logica original.
    if(!motivo && !sec) {
        const int32_t objetivos[3] = {destinoLocal(0,u[0]),destinoLocal(1,u[1]),destinoLocal(2,u[2])};
        if(!grupoAuto467(s.pos,objetivos)) motivo="AUTO: J2 EXCLUSIVO - TRAMO MIXTO";
        else if(!planoAuto467(s.pos,objetivos,-int32_t(altura)))
            motivo="AUTO: GIRO FUERA DEL PLANO CONFIRMADO";
    }
    bool ok=motivo==nullptr;
    if(ok){
        ++s.gen;s.eje=sec?2:0; s.velNeutral=false;
        s.esSec=sec;s.esAbs=!sec;s.esJog=false;
        if(sec)for(bool &h:s.home)h=false;
        else for(uint8_t a=0;a<3;a++)s.destino[a]=destinoLocal(a,u[a]);
        s.pulsos=s.ms=s.contacto1=s.contacto2=s.retro1=s.retro2=0;
        s.disparo1=s.disparo2=0;s.fase=PENDIENTE;
        s.msg=sec?"SECUENCIA ACEPTADA":"DESTINO LOCAL ACEPTADO";
    }
    portEXIT_CRITICAL(&mux);
    if(ok) { responder(202,"Orden aceptada"); return; }
    // Los mensajes son solo informativos: nunca autorizan ni reintentan.
    String detalle=motivo;
    if(ejeRechazado>=0) {
        uint8_t a=uint8_t(ejeRechazado);
        detalle+=" | Eje: "; detalle+=(a==0?"J1":a==1?"J2":"Z");
        if(magnitudLocal(destinoRechazado-actualRechazado)>MAX_DELTA_PULSOS[a] ||
           !dentroLocal(a,actualRechazado) || !dentroLocal(a,destinoRechazado)) {
            detalle+=" | Actual: "; detalle+=String((long)actualRechazado);
            detalle+=" | Destino: "; detalle+=String((long)destinoRechazado);
            detalle+=" | Delta: "; detalle+=String(magnitudLocal(destinoRechazado-actualRechazado));
            detalle+=" | Max delta: "; detalle+=String(MAX_DELTA_PULSOS[a]);
            detalle+=" pulsos";
        }
    }
    responder(409,detalle.c_str());
}
void stopWeb(bool liberar) {
    if(!PERMITIR_MOVIMIENTO_FISICO){responder(409,"MOVIMIENTO BLOQUEADO");return;}
    portENTER_CRITICAL(&mux);
    cancelarLocked(liberar?"DESENERGIZAR - REFERENCIAS INVALIDADAS":"STOP - REARMAR",liberar);
    portEXIT_CRITICAL(&mux); responder(200,"Orden de parada recibida");
}

// 10. INTERFAZ WEB ----------------------------------------------
// PASO 33C.4 | CONTROL FISICO CONTINUO: interfaz solo Python.


// 11. INICIALIZACION Y BUCLE WEB ---------------------------------
#include "velocidad_web.hpp"
#include "retirada_web.hpp"
#include "iman_web.hpp"

void setup() {
    salidaBaja(ENABLE); salidaBaja(MAGNET); salidaBaja(15); salidaBaja(16);
    for(uint8_t i=0;i<3;i++){salidaBaja(STEP[i]);salidaBaja(DIR[i]);pinMode(LIMIT[i],INPUT_PULLUP);}
    Serial.begin(115200);
    // Inicializar con ENABLE y STEP ya en LOW, antes de iniciar la tarea.
    inicializarComision();
    // Un arranque bloqueado queda aislado del control durante toda la sesion.
    if (!PERMITIR_MOVIMIENTO_FISICO) {
        // HARU 46.1: diagnostico de solo lectura; sin tarea de motores.
        MantenimientoLocal::iniciar();
        s.msg = motivoComision;
        bootComision = esp_random(); if (!bootComision) bootComision = 1;
        WiFi.mode(WIFI_AP); WiFi.setSleep(false);
        if (WiFi.softAP(SSID,PASSWORD,1,0,1)) {
            // Unico endpoint: GET /status. No registrar ordenes POST.
            server.on("/status",HTTP_GET,statusWeb);
            server.begin(); listo = true;
            Serial.println("WIFI SOLO LECTURA - CONTROL BLOQUEADO");
            Serial.println(WiFi.softAPIP());
        } else Serial.println("ERROR SOFTAP - MANTENIMIENTO SERIAL DISPONIBLE");
        return;
    }
    WiFi.mode(WIFI_AP); WiFi.setSleep(false);
    if(!WiFi.softAP(SSID,PASSWORD,1,0,1)){Serial.println("ERROR SOFTAP");return;}
    bootComision=esp_random(); if (!bootComision) bootComision=1;
    if(xTaskCreate(tareaControl,"ControlHome",4096,nullptr,1,nullptr)!=pdPASS){Serial.println("ERROR TAREA");return;}
    server.on("/",HTTP_GET,[]{responder(200,"SCARA 45 - MAGNET CONTROL");});
    server.on("/status",HTTP_GET,statusWeb); server.on("/control",HTTP_POST,controlWeb);
    server.on("/heartbeat",HTTP_POST,[]{latidoWeb(false);});
    server.on("/exchange",HTTP_POST,[]{latidoWeb(true);});
    server.on("/retreat",HTTP_POST,retiradaWeb);
    server.on("/nc_ack",HTTP_POST,confirmarNCCerradoWeb);
    server.on("/magnet",HTTP_POST,imanWeb);
    server.on("/velocity",HTTP_POST,velocidadWeb); server.on("/arm",HTTP_POST,armWeb);
    server.on("/home",HTTP_POST,[]{aceptarHomeOJog(false);}); server.on("/jog",HTTP_POST,[]{aceptarHomeOJog(true);}); server.on("/stop",HTTP_POST,[]{stopWeb(false);});
    server.on("/release",HTTP_POST,[]{stopWeb(true);});
    server.on("/seq",HTTP_POST,[]{aceptarNueva(true);});
    server.on("/abs",HTTP_POST,[]{aceptarNueva(false);});
    server.begin(); listo=true; Serial.println("PASO 45 - MAGNET CONTROL"); Serial.println(WiFi.softAPIP());
}
void loop(){
    if (!PERMITIR_MOVIMIENTO_FISICO) {
        // Reconocer NVS no modifica el permiso RAM de este arranque.
        MantenimientoLocal::atender();
        if (listo) server.handleClient();
        delay(5); return;
    }
    if(listo){bool c=WiFi.softAPgetStationNum()>0;portENTER_CRITICAL(&mux);s.conectado=c;
        if(!c&&s.armado)cancelarLocked("WIFI PERDIDO - REARMAR");portEXIT_CRITICAL(&mux);server.handleClient();}
    delay(2);
}
