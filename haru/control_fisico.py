"""HARU EDITION 45. AUTO continuo sin carga e iman mantenido con plazo validado. No es seguridad certificada."""
import os
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT','1')
import math, time, threading, json, ipaddress, logging
from urllib.error import URLError, HTTPError
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import pygame
from pygame._sdl2 import controller
from api38 import API
from plan_fisico import Memory, pose as pulsos_validos, centesimas
from plan_haru_4610 import rutina_automatica, resumen_ruta, estimar_iman_ms, altura_fase
from recuperar_nc import retirada_solicitada

BG,PANEL,RED,WHITE,GREEN,WARN='#151515','#262626','#e82e43','#ffffff','#80ee97','#ffce80'
AX={'LX':0,'LY':1,'RX':2,'RY':3,'LT':4,'RT':5}
BT={'A':0,'B':1,'X':2,'Y':3,'BACK':4,'START':6,'LB':9,'RB':10}
DEAD=.20
FRESH=.25
CFG=Path(__file__).with_name('config_33B.json')
logging.basicConfig(filename=str(Path(__file__).with_name('diagnostico_45.log')), level=logging.INFO, format='%(asctime)s %(message)s', encoding='utf-8')
DEFAULT={'ip':'192.168.4.1','o1':0.,'o2':-150.,'h':250.,'s1':1,'s2':1}

def load_cfg():
    """Cargar geometria previamente aprobada sin alterar calibraciones."""
    c=DEFAULT.copy()
    for path in (Path(__file__).with_name('geometria_31B.json'),CFG):
        try:
            d=json.loads(path.read_text(encoding='utf8'))
            v={k:d[k] for k in DEFAULT}
            v['ip']=str(ipaddress.IPv4Address(v['ip']))
            if not all(type(v[k]) in (int,float) and math.isfinite(v[k]) for k in ('o1','o2','h','s1','s2')):
                continue
            if abs(v['o1'])>360 or abs(v['o2'])>360 or not 0<v['h']<=400 or v['s1'] not in (-1,1) or v['s2'] not in (-1,1):
                continue
            c.update(v)
        except (OSError,ValueError,KeyError,TypeError):
            pass
    return c

def normalized(raw):
    return max(-1.,min(1.,raw/(32767. if raw>=0 else 32768.)))
def dz(x):
    return 0. if abs(x)<=DEAD else math.copysign((abs(x)-DEAD)/(1-DEAD),x)
def pose(local,c):
    """Cinematica directa de solo visualizacion, a partir de pulsos ordenados."""
    a=math.radians(c['o1']+c['s1']*local[0])
    # Nuevo cero J2: +28 pulsos nominales; geometria aproximada.
    b=math.radians(c['o2']+c['s2']*(local[1]+28*90/798))
    z=c['h']-local[2]
    x=260*math.cos(a)
    y=260*math.sin(a)
    return (x,y,z),(x+185*math.cos(a+b),y+185*math.sin(a+b),z)

def validate(d):
    if not isinstance(d.get('local'),list) or len(d['local'])!=3:
        raise ValueError('Telemetria local incompatible')
    r=d['rangeCenti']
    max_p=(r[0]*1138//9000,r[1]*798//9000,r[2])
    for i,v in enumerate(d['local']):
        p=d['pos'][i]*(-1 if i==2 else 1)
        if d['home'][i] and (type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=r[i]/100+.001 or not 0<=p<=max_p[i]):
            raise ValueError('Posicion fuera de ventana anunciada por firmware')
    return d

class PausaNC(RuntimeError):
    """Evento mecanico recuperable, no una perdida de Wi-Fi."""

class Link:
    """Un solo hilo posee la sesion HTTP. Sin cola de movimientos ni reintentos."""
    def __init__(self,ip,api=None):
        self.api=api or API(ip)
        self.lock=threading.Lock()
        self.end=threading.Event()
        self.stop=threading.Event()
        self.release=threading.Event()
        self.snapshot=(0.,False,(0.,0.,0.))
        self.operator_neutral=False
        self.action=None
        self.state=None
        self.stamp=0.
        self.note='CONECTANDO'
        self.mode='BLOQUEADO'
        self.failed=False
        self.last_uptime=None
        self.last_report=None
        self.thread=threading.Thread(target=self.run,daemon=True)
    def input(self,ok,axes,neutral=False):
        with self.lock:
            self.snapshot=(time.monotonic(),ok,axes)
            self.operator_neutral=bool(neutral)
    def command(self,cmd):
        with self.lock:
            if self.action is not None or self.stop.is_set() or self.end.is_set() or self.failed:
                return False
            self.action=cmd
            if cmd[0]=='arm':
                self.mode='ARMANDO'
            elif cmd[0]=='retreat':
                self.mode='RETIRADA'
            elif cmd[0]=='auto':
                self.mode='AUTO'
            return True
    def cancel(self):
        with self.lock:
            self.release.clear()
            self.stop.set()
            self.action=None
    def request_release(self):
        # Explicit request only. Never release as a consequence of network failure.
        with self.lock:
            if self.end.is_set() or self.failed or self.stop.is_set():
                return False
            self.action=None
            self.release.set()
            self.stop.set()
            return True
    def read(self):
        with self.lock:
            return self.state,self.stamp,self.note,self.mode,self.failed
    def put(self,d=None,note=None,mode=None,failed=None):
        with self.lock:
            if d is not None:
                self.state=d
                self.stamp=time.monotonic()
            if note is not None:
                self.note=note
            if mode is not None:
                self.mode=mode
            if failed is not None:
                self.failed=failed
    def fresh(self):
        with self.lock:
            t,ok,axes=self.snapshot
        if self.stop.is_set() or self.end.is_set() or not ok or time.monotonic()-t>FRESH:
            raise RuntimeError(f'Entrada del operador no vigente (edad={1000*(time.monotonic()-t):.0f} ms, permiso={ok}, STOP={self.stop.is_set()})')
        return axes
    def neutral_fresh(self):
        self.fresh()
        with self.lock:
            return self.operator_neutral
    def poll(self, retry_home=False, velocity_state=None):
        # GET sigue siendo estrictamente lectura. Solo una sesion activa renueva
        # mediante POST /exchange, sin orden de movimiento ni nuevo armado.
        renew=self.api.sid is not None and not self.stop.is_set() and not self.end.is_set()
        if renew:
            self.fresh()
        try:
            if velocity_state is not None:
                # No retransmitir una orden de velocidad aunque no llegue respuesta.
                d = validate(self.api.velocity(velocity_state, self.fresh()))
            else:
                d = validate(self.api.exchange() if renew else self.api.status())
        except (TimeoutError, URLError) as exc:
            transient=isinstance(exc,TimeoutError) or (isinstance(exc,URLError) and not isinstance(exc,HTTPError) and isinstance(exc.reason,TimeoutError))
            # Un unico nuevo intercambio de latido, con el MISMO token, solo
            # ante timeout transitorio y con margen antes del watchdog.
            # Nunca se repite /arm, /seq, /abs, /jog ni /release.
            if velocity_state is not None or not (renew and transient and self.api.last_beat>0 and time.monotonic()-self.api.last_beat<1.55):
                raise
            self.fresh()
            logging.warning('Exchange timeout: un solo intento de latido con sesion vigente')
            d=validate(self.api.exchange(timeout=.45))
            self.fresh()
        uptime=d['uptimeMs']
        if self.last_uptime is not None and uptime<self.last_uptime:
            logging.error('ESP32 reiniciado: uptime %s -> %s; resetReason=%s',self.last_uptime,uptime,d['resetReason'])
            self.put(d=d)
            self.last_uptime=uptime
            if renew:
                raise RuntimeError('ESP32 reiniciado; resetReason='+str(d['resetReason']))
        self.last_uptime=uptime
        report=(d['msg'],d['arm'],d['hold'],d['busy'],d['lim'],tuple(d['home']),d.get('eje'))
        if report!=self.last_report:
            logging.info('ESTADO %s | pos=%s | latidoEdadMs=%s | uptime=%s | resetReason=%s',report,d['pos'],d.get('latidoEdadMs'),uptime,d['resetReason'])
            self.last_report=report
        if d.get('primerFallo') not in (None,'NINGUNO'):
            key=(d.get('falloMs'),d.get('primerFallo'))
            if getattr(self,'last_fault_key',None)!=key:
                logging.error('PRIMER FALLO %s', {k:d.get(k) for k in ('primerFallo','faseFallo','falloMs','falloEdad','falloNC','falloEje','falloWifi')})
                self.last_fault_key=key
        self.put(d=d)
        return d
    def release_session(self):
        self.put(mode='BLOQUEADO',note='B: comprobando reposo antes de desenergizar')
        with self.lock:
            self.action=None
        try:
            d=self.poll()
            if not d['physicalReady']:
                self.put(note='Solo lectura: desenergizacion no autorizada');return
            if d['busy']:
                self.stop_session('B durante movimiento: STOP, no liberar')
                return
            if d['control'] and self.api.sid is None:
                self.put(note='B rechazado: otro control vigente')
                return
            with self.lock:
                t,ok,axes=self.snapshot
                permitted=self.release.is_set() and not self.end.is_set() and ok and not any(axes) and time.monotonic()-t<FRESH
            if not permitted:
                self.stop_session('B cancelado: confirmacion no vigente')
                return
            self.api.release()
            deadline=time.monotonic()+1.8
            while time.monotonic()<deadline:
                d=self.poll()
                if not d['arm'] and not d['hold'] and not d['busy'] and not d['control'] and not any(d['home']):
                    self.put(note='DESENERGIZADO | HOME invalidado',mode='BLOQUEADO')
                    logging.info('B release confirmed')
                    return
                time.sleep(.10)
            raise RuntimeError('Desenergizacion no confirmada')
        except Exception as e:
            logging.exception('B release not confirmed')
            self.stop_session('B NO CONFIRMADO: '+str(e)[:80])
            self.put(failed=True,mode='BLOQUEADO')

    def safe(self,d,allow_home_contact=False):
        if d.get("ncPausa") and d["control"] and d["arm"] and d["hold"] and not d["term"] and d["valid"]:
            raise PausaNC("NC abierto: AUTO cancelado, sesion conservada")
        if d['term'] or not d['valid'] or (d['lim'] and not allow_home_contact):
            raise RuntimeError('Fallo termico o final NC abierto')
        if not d['control'] or not d['arm'] or not d['hold']:
            raise RuntimeError('Control, armado o sujecion perdidos: '+str(d.get('msg','')))
    def stop_session(self,why):
        logging.info('STOP: %s',why)
        self.put(mode='BLOQUEADO',note=why)
        with self.lock:
            self.action=None
        if self.api.sid is None:
            return
        try:
            self.api.stop()
            d=self.poll()
            if d['arm'] or d['busy']:
                self.put(note=why+' | STOP solicitado, aun no confirmado')
            else:
                self.put(note=why+' | STOP confirmado, sujecion '+('activa' if d['hold'] else 'NO activa'))
        except Exception as e:
            logging.exception('STOP no confirmado; causa inicial: %s',why)
            self.put(note=why+' | STOP no confirmado; corte fisico si hay riesgo',failed=True)
    def arm(self,d):
        if not d['physicalReady']:
            raise RuntimeError('Puesta en marcha fisica bloqueada en firmware')
        if any(self.fresh()):
            raise RuntimeError('Sticks no neutros al armar')
        if d['arm'] or d['busy'] or d['control'] or d['term'] or not d['valid'] or d['lim']:
            raise RuntimeError('No disponible para armar')
        # Acquire without implicit automatic heartbeat, so an intervening cancel cannot renew.
        sid=int(self.api.request('/control',{'boot':d['bootId'],'commission':1}))
        if not 1<=sid<=4294967295:
            raise RuntimeError('Sesion invalida')
        self.api.sid=sid
        self.api.last_beat=0.
        self.fresh()
        d=self.poll()
        self.fresh()
        if d['arm'] or d['busy'] or not d['control'] or d['lim'] or d['term'] or not d['valid']:
            raise RuntimeError('Estado cambio al adquirir')
        self.api.order('/arm',d)
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            self.fresh()
            d=self.poll()
            if d['term'] or d['lim'] or not d['valid'] or not d['arm'] or not d['control'] or d['busy']:
                raise RuntimeError('Armado no confirmado')
            if d['hold']:
                self.fresh()
                self.put(mode='MANUAL',note='Armado. A: HOME secuencial; sticks tras HOME.')
                return d
            time.sleep(.06)
        raise RuntimeError('Sin confirmacion de sujecion')
    def wait_order(self, goal, expected, timeout=185., magnet=False):
        """Esperar confirmacion de contador; nunca repetir una orden perdida."""
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            self.fresh(); d=self.poll(); self.safe(d)
            if d['magnet']!=magnet or not all(d['home']): raise RuntimeError('AUTO: referencia o estado de iman perdido')
            if not d['busy']:
                if d['msg']!=expected or tuple(d['pos'])!=tuple(goal):
                    raise RuntimeError('AUTO: destino no confirmado')
                return d
            self.end.wait(.08)
        raise RuntimeError('AUTO: tiempo agotado')
    def magnet(self,d,on,travel=False):
        self.safe(d)
        if not d['physicalReady'] or not d['magnetReady'] or d['busy'] or not all(d['home']):
            raise RuntimeError('Iman fisico no autorizado')
        if any(self.fresh()): raise RuntimeError('Ensayo: sticks neutros')
        if on and travel and not (d.get('magnetContinuous') or d.get('magnetTravelMs')):
            raise RuntimeError('IMAN: MAX_ON_MS sin autorizar')
        self.api.order('/magnet',d,{'on':int(on),'test':1,'travel':int(travel)})
        end=time.monotonic()+1.
        while time.monotonic()<end:
            self.fresh(); d=self.poll(); self.safe(d)
            if d['magnet']==on:
                self.put(note=(('IMAN ON | continuo' if d.get('magnetContinuous') else 'IMAN ON | plazo limitado') if travel else 'IMAN: pulso de 1 s sin carga') if on else 'IMAN OFF')
                return d
            self.end.wait(.05)
        raise RuntimeError('Iman: estado no confirmado')
    def auto(self,d,complete,poses,origen,iman=False):
        """Un unico hilo ejecuta la cola local, solo con permisos y HOME reales.
        El firmware verifica cada tramo por separado. No reanuda tras STOP.
        """
        self.safe(d)
        if not d['physicalReady'] or not d['autoReady']:
            raise RuntimeError('AUTO fisico bloqueado')
        if d['busy'] or d['magnet'] or not all(d['home']) or any(self.fresh()) or (d['bootId'],tuple(d['pos']),tuple(d['rangeCenti']))!=origen:
            raise RuntimeError('AUTO requiere reposo y HOME vigente')
        range_centi=tuple(d['rangeCenti'])
        q=rutina_automatica(d['pos'],poses,complete,range_centi,iman=iman)
        if iman=='travel' and (not d.get('magnetReady') or (not d.get('magnetContinuous') and estimar_iman_ms(d['pos'],q)>d.get('magnetTravelMs',0))):
            # Rechazar antes de mover; nunca alargar el plazo ni reactivar la bobina.
            self.put(mode='MANUAL',note=f"AUTO NO INICIADO: ruta requiere {estimar_iman_ms(d['pos'],q)/1000:.1f} s; permiso {d.get('magnetTravelMs',0)/1000:.1f} s")
            return d
        self.put(mode='AUTO',note='AUTO SIN PIEZA | BACK cancela')
        magnet=False
        while q:
            self.fresh(); d=self.poll(); self.safe(d)
            if d['busy'] or d['magnet']!=magnet or not all(d['home']): raise RuntimeError('AUTO: estado inesperado')
            kind,val=q.popleft()
            if kind=='move':
                antes=tuple(d['pos'])
                ejes=tuple(i for i in range(3) if antes[i]!=val[i])
                logging.info('46.10 %s ORDEN ejes=%s inicio=%s destino=%s', 'START' if complete else 'Y',ejes,antes,val)
                try:
                    self.fresh(); self.api.order('/abs',d,{**centesimas(val,range_centi),'dry':1,'altura':altura_fase(d['pos'],val),'withMagnet':int(magnet)})
                    d=self.wait_order(val,'DESTINO LOCAL COMPLETADO',magnet=magnet)
                except Exception:
                    logging.exception('46.10 FALLO fase ejes=%s destino=%s',ejes,val)
                    raise
                logging.info('46.10 FIN ejes=%s pos=%s n=%s ms=%s msg=%s',ejes,d.get('pos'),d.get('n'),d.get('ms'),d.get('msg'))
            elif kind=='magnet':
                d=self.magnet(d,val,travel=val);magnet=val
            elif kind=='magnet_test':
                # Pulso estacionario original de 1 s. No mover hasta OFF confirmado.
                d=self.magnet(d,True)
                end=time.monotonic()+3.
                while time.monotonic()<end:
                    self.fresh();d=self.poll();self.safe(d)
                    if d['busy'] or not all(d['home']):raise RuntimeError('Iman: estado inesperado')
                    if not d['magnet']:break
                    self.end.wait(.05)
                else:raise RuntimeError('Iman OFF no confirmado; STOP')
            elif kind=='wait':
                end=time.monotonic()+val
                while time.monotonic()<end:
                    self.fresh(); d=self.poll(); self.safe(d)
                    if d['busy'] or d['magnet']!=magnet or not all(d['home']): raise RuntimeError('AUTO: estado inesperado')
                    self.end.wait(.08)
        self.put(mode='MANUAL',note='AUTO sin pieza completo | centra los sticks')
        return d
    def pausa_nc(self,d):
        """Abandonar la orden en curso, sin STOP ni borrado del token."""
        with self.lock:
            # No perder una retirada deliberada encolada durante el intercambio.
            queued=self.action is not None and self.action[0]=='retreat' and d['ncPausa']==(1<<self.action[1])
            if not queued:self.action=None
        self.put(d=d,mode='RETIRADA' if queued else 'NC_PAUSA',note='NC: centra sticks, confirma contacto y aleja solo el eje afectado')

    def retreat(self,d,a):
        """Recuperacion de NC con la misma sesion y posicion estimada."""
        if self.api.sid is None:
            return self.retreat_legacy(d,a)
        if (d['ncPausa']!=(1<<a) or d['lim'] not in (0,1<<a) or d['busy'] or
                not d['arm'] or not d['hold'] or not d['control'] or d.get('ncRetiroBloqueado',True)):
            raise RuntimeError('Retirada NC no disponible')
        if not retirada_solicitada(a,self.fresh()):
            self.pausa_nc(d);return d
        path='/retreat' if d['lim'] else '/nc_ack'
        self.api.order(path,d,{'a':a,'d':int(a!=2),'confirm':1})
        end=time.monotonic()+2.4
        while time.monotonic()<end:
            axes=self.fresh(); d=self.poll()
            if not d['ncPausa'] and not d['busy'] and not d['lim'] and d['arm'] and d['hold'] and d['control']:
                self.put(mode='NC_LIBERADO',note='NC liberado | centra sticks | HOME necesario antes de AUTO')
                return d
            if not retirada_solicitada(a,axes):
                raise RuntimeError('Retirada interrumpida por operador; STOP')
            self.end.wait(.04)
        raise RuntimeError('Retirada no confirmada')

    def retreat_legacy(self,d,a):
        """Retirada voluntaria con torque ya presente. Sin armar ni repetir."""
        if not d['physicalReady'] or d['lim']!=(1<<a) or d['arm'] or d['busy'] or not d['hold'] or d.get('ncRetiroBloqueado',True):
            raise RuntimeError('Retirada NC no disponible')
        if not retirada_solicitada(a,self.fresh()): raise RuntimeError('Mantener stick de retirada')
        sid=int(self.api.request('/control',{'boot':d['bootId'],'commission':1}))
        if not 1<=sid<=4294967295: raise RuntimeError('Sesion invalida')
        self.api.sid=sid
        d=self.poll()
        if not retirada_solicitada(a,self.fresh()) or d['lim']!=(1<<a) or not d['hold']:
            raise RuntimeError('Condicion NC cambio')
        self.api.order('/retreat',d,{'a':a,'d':int(a!=2),'confirm':1})
        end=time.monotonic()+2.
        while time.monotonic()<end:
            if not retirada_solicitada(a,self.fresh()): raise RuntimeError('Retirada cancelada por operador')
            # Consultar antes de renovar: una retirada completa invalida la sesion.
            d=validate(self.api.status(timeout=.20)); self.put(d=d)
            if not d['busy'] and not d['arm'] and not d['control'] and not d['lim'] and d['msg']=='NC LIBERADO - NUEVO HOME REQUERIDO':
                self.api.sid=None; self.put(mode='BLOQUEADO',note='NC liberado | nuevo HOME requerido'); return d
            self.fresh(); self.api.exchange(timeout=.20)
            self.end.wait(.04)
        raise RuntimeError('Retirada no confirmada')
    def run(self):
        pending = None
        deadline = 0.
        goal = None
        d = None
        try:
            while not self.end.is_set():
                if self.stop.is_set():
                    
                    if self.release.is_set():
                        self.release_session()
                        self.release.clear()
                    else:
                        self.stop_session('BLOQUEO SOLICITADO')
                    pending=None
                    self.stop.clear()
                    if self.failed:
                        break
                if self.api.sid is not None:
                    self.fresh()
                # Consigna y telemetria en una sola peticion durante el control manual.
                # Las operaciones discretas siguen utilizando /exchange.
                with self.lock:
                    cmd = self.action
                    self.action = None
                continuo = (self.api.sid is not None and pending is None and not cmd
                            and d is not None and all(d['home']) and d['arm'] and d['hold']
                            and not d.get('ncPausa') and self.read()[3] not in ('NC_LIBERADO','NC_PAUSA','RETIRADA')
                            and (not d['busy'] or d['velActive']))
                d = self.poll(retry_home=pending == 'home',
                              velocity_state=d if continuo else None)
                if self.stop.is_set():
                    continue
                if d.get('ncPausa') and self.api.sid is not None:
                    pending=None
                    if cmd and cmd[0]=='retreat' and not d['busy']:
                        d=self.retreat(d,cmd[1]);continue
                    self.pausa_nc(d)
                    self.end.wait(.08);continue
                if self.read()[3]=='NC_LIBERADO' and self.api.sid is not None:
                    # La UI envia cero solo tras neutral real; no aceptar stick sostenido.
                    if self.neutral_fresh():
                        d=validate(self.api.velocity(d,(0.,0.,0.)))
                        self.put(d=d,mode='MANUAL',note='Control recuperado | posicion estimada; AUTO requiere HOME')
                    self.end.wait(.08);continue
                if cmd and cmd[0]=='retreat' and self.api.sid is None:
                    d=self.retreat(d,cmd[1]); continue
                if cmd and cmd[0]=='arm' and self.api.sid is None:
                    d=self.arm(d)
                    cmd=None
                    pending=None
                    time.sleep(.06)
                    continue
                if self.api.sid is not None:
                    axes=self.fresh()
                    self.safe(d,pending=='home' and d['busy'])
                    if pending:
                        if time.monotonic()>deadline:
                            raise RuntimeError('Tiempo maximo de orden')
                        if not d['busy']:
                            expected={'home':'HOME SECUENCIAL COMPLETADO - 3 EJES','move':'DESTINO LOCAL COMPLETADO','jog':'JOG COMPLETADO - SIN HOME'}[pending]
                            if d['msg']!=expected or (pending in ('home','move') and (not all(d['home']) or d['pos']!=goal)):
                                raise RuntimeError('Orden no confirmada: '+str(d.get('msg','')))
                            self.put(mode='MANUAL',note='HOME de 3 ejes completado' if pending=='home' else ('Ajuste completado' if pending=='jog' else 'Destino confirmado por contador'))
                            pending=None
                            # A fresh neutral is required after a home/jog in UI; no command same cycle.
                            time.sleep(.06)
                            continue
                    elif d['busy'] and not d['velActive']:
                        raise RuntimeError('Movimiento inesperado')
                    elif d['velActive']:
                        if cmd:
                            raise RuntimeError('Orden discreta durante movimiento continuo')
                        self.put(mode='MOVIENDO', note='Velocidad continua | BACK cancela')
                    elif cmd and cmd[0]=='auto':
                        try:
                            d=self.auto(d,*cmd[1:])
                        except PausaNC:
                            d=self.read()[0];self.pausa_nc(d)
                        except RuntimeError as exc:
                            # Un NC puede abrir entre el ultimo GET y el POST ABS.
                            # Solo un rechazo 409 seguido de pausa autenticada es recuperable.
                            if not str(exc).startswith('HTTP 409:'):raise
                            d=self.poll()
                            if not d.get('ncPausa'):raise
                            self.pausa_nc(d)
                        pending=None; continue
                    elif cmd and cmd[0]=='magnet':
                        d=self.magnet(d,cmd[1],travel=bool(cmd[1])); continue
                    elif cmd and cmd[0]=='home':
                        if any(axes):
                            raise RuntimeError('Sticks no neutros')
                        if all(d['home']) and any(v>5 for v in d['local']):
                            raise RuntimeError('HOME de proximidad: volver cerca de ceros primero')
                        self.fresh()
                        self.api.order('/seq',d,{'confirm':1})
                        pending='home'
                        goal=[0,0,0]
                        deadline=time.monotonic()+65
                        self.put(mode='HOMING',note='HOME Z > J1 > J2 | BACK cancela')
                    elif cmd and cmd[0]=='jog':
                        a,dr=cmd[1:]
                        if any(axes) or d['home'][a]:
                            raise RuntimeError('JOG requiere stick neutro y eje sin HOME')
                        self.fresh()
                        self.api.order('/jog',d,{'a':a,'d':dr})
                        pending='jog'
                        deadline=time.monotonic()+5
                        self.put(mode='AJUSTE',note='JOG de proximidad | BACK cancela')
                    elif continuo:
                        self.put(mode='MANUAL', note='Control continuo | sticks habilitados tras neutral')
                elif d['arm'] or d['busy'] or d['control']:
                    self.put(note='Otro controlador o sesion aun vigente; no armar',mode='BLOQUEADO')
                else:
                    # Telemetria recibida sin sesion: actualizar solo el mensaje.
                    # No armar, no adquirir una sesion ni cambiar los permisos.
                    if self.read()[2] == 'CONECTANDO':
                        self.put(note='Conectado | sin sesion de control',mode='BLOQUEADO')
                self.end.wait((.22 if pending == 'home' else .08) if self.api.sid is not None else .50)
        except Exception as e:
            logging.exception('CONTROL BLOQUEADO')
            self.stop_session('CONTROL BLOQUEADO: '+str(e)[:110])
            self.put(failed=True,mode='BLOQUEADO')
        finally:
            if self.api.sid is not None:
                self.stop_session('CIERRE DE CONTROL')

class App:
    """Interfaz Tk: lectura del mando, permisos del operador y visualizacion 3D."""
    def __init__(self,root):
        self.root=root
        root.title('SCARA CONTROL CENTER | 45 - HARU EDITION')
        root.geometry('1360x850')
        root.minsize(980,680)
        root.configure(bg=BG)
        self.cfg=load_cfg()
        self.memory=Memory(Path(__file__).with_name('poses_fisicas_42.json'))
        self.origen_auto=None
        self.confirmar_auto=tk.BooleanVar(value=False)
        self.confirmar_iman=tk.BooleanVar(value=False)
        self.auto_iman=tk.BooleanVar(value=False)
        self.trigger_prev=(False,False)
        self.retreat_neutral=False
        self.prev_nc_mode=None
        self.link=None
        self.pad=None
        self.prev={}
        self.neutral_seen=False
        self.current_neutral=False
        self.last_draw=0.
        self.last_state=None
        self.b_since=None
        self.last_note=''
        self.closed=False
        self.notice_until=0.
        pygame.init()
        controller.init()
        h=tk.Frame(root,bg=RED)
        h.pack(fill='x')
        tk.Label(h,text='SCARA / CONTROL CENTER',font=('Arial',23,'bold'),bg=RED,fg=WHITE,padx=20,pady=13).pack(side='left')
        tk.Label(h,text='45 | HARU EDITION',bg=RED,fg=WHITE,font=('Arial',12,'bold'),padx=20).pack(side='right')
        main=tk.Frame(root,bg=BG)
        main.pack(fill='both',expand=True,padx=12,pady=12)
        side=tk.Frame(main,bg=PANEL,width=365)
        side.pack(side='right',fill='y',padx=(10,0))
        side.pack_propagate(False)
        def lab(t,sz=11,color=WHITE,b=False):
            x=tk.Label(side,text=t,bg=PANEL,fg=color,font=('Arial',sz,'bold' if b else 'normal'),anchor='w',justify='left',wraplength=340)
            x.pack(fill='x',padx=12,pady=2)
            return x
        def btn(t,f,c=RED):
            x=tk.Button(side,text=t,command=f,bg=c,fg=WHITE,relief='flat',font=('Arial',10,'bold'),pady=5)
            x.pack(fill='x',padx=12,pady=3)
            return x
        lab('SMOOTH MOTION | FISICO',15,b=True)
        r=tk.Frame(side,bg=PANEL)
        r.pack(fill='x',padx=12,pady=3)
        tk.Label(r,text='IP ESP32',bg=PANEL,fg=WHITE).pack(side='left')
        self.ip=tk.StringVar(value=self.cfg['ip'])
        tk.Entry(r,textvariable=self.ip,width=16).pack(side='right')
        self.conn=btn('CONECTAR',self.connect)
        self.state=lab('SIN CONEXION',12,WARN,True)
        self.padlabel=lab('MANDO: --',10)
        self.safety=tk.BooleanVar()
        self.prox=tk.BooleanVar()
        self.manual=tk.BooleanVar()
        def check(t,v):
            tk.Checkbutton(side,text=t,variable=v,bg=PANEL,fg=WHITE,selectcolor=BG,activebackground=PANEL,activeforeground=WHITE,wraplength=325,justify='left',anchor='w').pack(fill='x',padx=10,pady=2)
        check('Comision sin carga: zona libre, retencion Z independiente y corte fisico accesible.',self.safety)
        self.back=btn('ARMAR / BLOQUEAR (BACK)',self.toggle_arm)
        check('HOME: tres ejes cerca de NC, cerrados; camino libre.',self.prox)
        self.homebtn=btn('HOME SECUENCIAL (A)',self.home)
        check('Habilitar sticks (solo tras probar HOME)',self.manual)
        self.manual.trace_add('write',lambda *_:setattr(self,'neutral_seen',False))
        self.adjust=btn('AJUSTE PREVIO SIN HOME',self.toggle_adjust,'#41414a')
        self.jogframe=tk.Frame(side,bg=PANEL)
        self.jaxis=tk.StringVar(value='Z')
        ttk.Combobox(self.jogframe,textvariable=self.jaxis,values=('J1','J2','Z'),state='readonly',width=5).pack(side='left')
        tk.Button(self.jogframe,text='JOG -',command=lambda:self.jog(0)).pack(side='left',expand=True,fill='x')
        tk.Button(self.jogframe,text='JOG +',command=lambda:self.jog(1)).pack(side='left',expand=True,fill='x')
        self.stopbtn=btn('STOP / BLOQUEAR',self.stop,'#7a2029')
        ttk.Separator(side).pack(fill='x',padx=12,pady=4)
        self.flags=lab('ARMADO / SUJECION: --')
        self.nc=lab('NC: --')
        self.refs=lab('HOME: --')
        self.local=lab('LOCAL: --',11,GREEN,True)
        self.xyz=lab('XYZ: --',11,GREEN,True)
        self.temp=lab('ESP32: --')
        self.msg=lab('Sin datos',10,WARN)
        lab('Sticks: izq. J1/Z, der. J2. A HOME | BACK STOP | B (1 s) desenergiza en reposo.',9)
        lab('B: soporte Z obligatorio. Pierde HOME. STOP no es corte fisico.',9,WARN)
        self.fig=Figure(figsize=(7,6),facecolor=BG)
        self.ax=self.fig.add_subplot(111,projection='3d',facecolor=BG)
        ax=self.ax
        ax.set(xlim=(-460,460),ylim=(-460,460),zlim=(0,420),xlabel='X (mm)',ylabel='Y (mm)',zlabel='Altura (mm)')
        ax.set_box_aspect((920,920,420))
        ax.view_init(25,-65)
        for a in (ax.xaxis,ax.yaxis,ax.zaxis):
            a.label.set_color('#b9b9c2')
            a.set_tick_params(colors='#b9b9c2')
            a.pane.set_facecolor('#24242b')
            a.pane.set_edgecolor('#575761')
        ax.plot([0,0],[0,0],[0,400],color='#8291a1',lw=9,alpha=.7)
        self.lines=[ax.plot([],[],[],color=c,lw=w,solid_capstyle='round')[0] for c,w in [(WHITE,12),('#efbd16',11),('#e0a33a',3)]]
        self.joints=ax.plot([],[],[],'o',color=RED,markersize=8,linestyle='None')[0]
        self.tip=ax.plot([],[],[],'o',color='#a2bfd1',markersize=11,linestyle='None')[0]
        center=tk.Frame(main,bg=BG)
        center.pack(side='left',fill='both',expand=True)
        self.canvas=FigureCanvasTkAgg(self.fig,master=center)
        # Reservar el panel inferior antes de expandir la grafica.
        auto=tk.Frame(center,bg=PANEL);auto.pack(side='bottom',fill='x',pady=(4,0))
        self.memlabel=tk.Label(auto,bg=PANEL,fg=WHITE,font=('Arial',11,'bold'),anchor='w');self.memlabel.pack(fill='x',padx=8,pady=4)
        self.maglabel=tk.Label(auto,text='IMAN FISICO: -- | AUTO: BLOQUEADO',bg=PANEL,fg=WARN,anchor='w');self.maglabel.pack(fill='x',padx=8)
        controls=tk.Frame(auto,bg=PANEL);controls.pack(fill='x',padx=6,pady=4)
        for label,fn in [('X HOME',lambda:self.save_pose('home')),('LB RECOGIDA',lambda:self.save_pose('recogida')),('RB ENTREGA',lambda:self.save_pose('entrega')),('Y REGRESAR',lambda:self.start_auto(False)),('START AUTO',lambda:self.start_auto(True))]:
            tk.Button(controls,text=label,command=fn,bg=RED,fg=WHITE,relief='flat').pack(side='left',expand=True,fill='x',padx=2)
        self.ncconfirm=tk.BooleanVar()
        tk.Checkbutton(auto,text='Retirada NC: contacto comprobado fisicamente; mantener stick alejandose',variable=self.ncconfirm,bg=PANEL,fg=WHITE,selectcolor=BG,activebackground=PANEL,activeforeground=WHITE).pack(anchor='w',padx=6)
        tk.Label(auto,text='Z AUTO: altura adaptable | HOME: X opcional, si no cero mecanico',bg=PANEL,fg=WARN,anchor='w').pack(fill='x',padx=8)
        tk.Checkbutton(auto,text='AUTO sin carga: confirme NUEVO barrido Z ascendente antes de J2 (START/Y), incluidos puntos intermedios y diagonales J1+Z',variable=self.confirmar_auto,command=self.confirmar_barrido,bg=PANEL,fg=WHITE,selectcolor=BG,activebackground=PANEL,activeforeground=WHITE).pack(anchor='w',padx=6)
        tk.Checkbutton(auto,text='Iman SIN PIEZA: circuito/plazo verificados; LT ON, RT OFF',variable=self.confirmar_iman,bg=PANEL,fg=WHITE,selectcolor=BG,activebackground=PANEL,activeforeground=WHITE).pack(anchor='w',padx=6)

        tk.Checkbutton(auto,text='AUTO con iman (ON hasta entrega; plazo autorizado)',variable=self.auto_iman,bg=PANEL,fg=WHITE,selectcolor=BG,activebackground=PANEL,activeforeground=WHITE).pack(anchor='w',padx=6)

        self.canvas.get_tk_widget().pack(side='top',fill='both',expand=True)
        self.show_memory()
        self.draw(None)
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.after(35,self.tick)
    def show_memory(self):
        home='HOME X OK' if 'home' in self.memory.poses else 'HOME MECANICO'
        self.memlabel.config(text='POSES FISICAS: '+home+' | '+' | '.join(k.upper()+(' OK' if k in self.memory.poses else ' --') for k in ('recogida','entrega')))
    def ready_for_pose(self):
        d=self.available()
        if not d or not d['physicalReady'] or not d['arm'] or not d['hold'] or d['busy'] or d['magnet'] or not all(d['home']) or d['lim'] or d.get('ncPausa') or d.get('ncRevision') or not self.current_neutral or not self.safety.get() or self.link.read()[3]!='MANUAL':
            self.notice('Requiere permiso fisico, HOME vigente y reposo.');return None
        return d
    def save_pose(self,name):
        d=self.ready_for_pose()
        if not d:return
        try:self.memory.configure(d['rangeCenti']);self.memory.save(name,d['pos']);self.show_memory();self.confirmar_auto.set(False);self.notice('Pose fisica guardada: '+name)
        except (OSError,ValueError) as e:self.notice(str(e))
    def clear_altura(self, seguridad=True):
        # Invalidar la autorizacion de recorrido (no existe plano manual).
        self.origen_auto=None
        self.confirmar_auto.set(False)
        if seguridad:
            self.confirmar_iman.set(False)
    def confirmar_barrido(self):
        # Una confirmacion corresponde a la pose de origen y las poses actuales.
        self.origen_auto=None
        if not self.confirmar_auto.get():return
        d=self.ready_for_pose()
        if d is None:
            self.confirmar_auto.set(False);return
        self.origen_auto=(d['bootId'],tuple(d['pos']),tuple(d['rangeCenti']))
        try:
            completo=all(k in self.memory.poses for k in ('recogida','entrega'))
            q=rutina_automatica(d['pos'],self.memory.poses,completo,d['rangeCenti'])
            vuelta=rutina_automatica(d['pos'],self.memory.poses,False,d['rangeCenti'])
            self.notice(resumen_ruta(d['pos'],q)+' | Y: '+resumen_ruta(d['pos'],vuelta))
        except ValueError as e:
            self.confirmar_auto.set(False);self.origen_auto=None;self.notice(str(e))
    def start_auto(self,complete):
        d=self.ready_for_pose()
        if not d:return
        if not d['autoReady'] or not self.confirmar_auto.get() or self.origen_auto!=(d['bootId'],tuple(d['pos']),tuple(d['rangeCenti'])):
            self.notice('AUTO: confirma espacio libre en las alturas de giro adaptativas.');return
        self.memory.configure(d['rangeCenti'])
        try:rutina_automatica(d['pos'],self.memory.poses,complete,d['rangeCenti'])
        except ValueError as e:self.notice(str(e));return
        # La preferencia de sticks y la confirmacion electrica sobreviven
        # una rutina normal. La autorizacion del barrido no es permanente.
        iman=False
        if complete and self.auto_iman.get():
            if not self.confirmar_iman.get():
                self.notice('AUTO con iman bloqueado: confirma circuito y plazo verificados.');return
            if not d.get('magnetReady') or not (d.get('magnetContinuous') or d.get('magnetTravelMs')):
                self.notice('AUTO con iman bloqueado: MAX_ON_MS=0 o permiso perdido (config_iman.hpp).');return
            iman='travel'
            q=rutina_automatica(d['pos'],self.memory.poses,complete,d['rangeCenti'],iman=iman)
            requerido=estimar_iman_ms(d['pos'],q)
            if not d.get('magnetContinuous') and requerido>d['magnetTravelMs']:
                self.notice(f"AUTO no iniciado: requiere {requerido/1000:.1f} s, autorizado {d['magnetTravelMs']/1000:.1f} s.");return
        if self.link.command(('auto',complete,dict(self.memory.poses),self.origen_auto,iman)):
            self.neutral_seen=False
            # Mantener el barrido aprobado solo si al terminar se vuelve
            # exactamente a su origen, con las mismas poses y arranque.
    def set_magnet(self,on):
        d=self.available()
        if not d or not d['physicalReady'] or not d['magnetReady'] or d['busy'] or not d['arm'] or not d['hold'] or not all(d['home']) or d['lim'] or not self.safety.get() or self.link.read()[3]!='MANUAL':
            self.notice('Iman: requiere reposo, HOME y permiso.');return
        if on and (not self.confirmar_iman.get() or d['magnet']):
            self.notice('Confirma ensayo de iman sin pieza y circuito verificado.');return
        if on and not (d.get('magnetContinuous') or d.get('magnetTravelMs')):
            self.notice('LT bloqueado: MAX_ON_MS=0. No se activa un pulso de 1 s.');return
        # Cada flanco LT/RT es una orden explicita. No renovar plazo ON.
        # Mantener la preferencia de sticks; exigir neutral antes de mover.
        if self.link.command(('magnet',on)):
            self.neutral_seen=False
    def connect(self):
        self.clear_altura()
        if self.link and self.link.thread.is_alive():
            self.link.cancel()
            self.link.end.set()
            self.conn.config(text='CONECTAR')
            return
        try:
            self.cfg['ip']=str(ipaddress.IPv4Address(self.ip.get().strip()))
            CFG.write_text(json.dumps(self.cfg,indent=2),encoding='utf8')
        except (ValueError,OSError) as e:
            self.msg.config(text=str(e))
            return
        self.safety.set(False)
        self.prox.set(False)
        self.manual.set(False)
        self.neutral_seen=False
        self.link=Link(self.cfg['ip'])
        self.link.thread.start()
        self.conn.config(text='DESCONECTAR')
        self.root.focus_set()
    def notice(self,text):
        self.msg.config(text=text)
        self.notice_until=time.monotonic()+10
        logging.info('UI: %s',text)
    def stop(self):
        self.clear_altura()
        self.notice_until=0.
        self.safety.set(False)
        self.prox.set(False)
        self.manual.set(False)
        self.neutral_seen=False
        self.ncconfirm.set(False)
        self.retreat_neutral=False
        if self.link:
            self.link.cancel()
    def available(self):
        if not self.link or not self.link.thread.is_alive():
            return None
        d,t,_,mode,fail=self.link.read()
        return d if d and time.monotonic()-t<1.4 and not fail else None
    def toggle_arm(self):
        d=self.available()
        if self.link and (self.link.api.sid is not None or self.link.read()[3] in ('ARMANDO','RETIRADA','AUTO') or (d and d['arm'])):
            self.stop()
            return
        if not d or not self.pad or not self.safety.get() or not self.neutral_seen or not self.current_neutral or d['busy'] or d['control'] or d['lim'] or d['term'] or not d['valid']:
            self.notice('Para armar: conexion, mando neutro, confirmacion y NC cerrados.')
            return
        if not d['physicalReady']:
            self.notice(d.get('commissionReason','Puesta en marcha fisica bloqueada en firmware'))
            return
        self.link.command(('arm',))
        self.root.focus_set()
    def home(self):
        d=self.available()
        if not d or not self.link or self.link.read()[3]!='MANUAL' or self.link.api.sid is None or not d['arm'] or not d['hold'] or d['busy'] or d['lim'] or not self.prox.get() or not self.neutral_seen or not self.current_neutral:
            self.notice('A: requiere armado, sticks neutros, NC cerrados y confirmar cercania.')
            return
        if all(d['home']) and any(v>5 for v in d['local']):
            self.notice('Acerca a ceros antes de HOME.')
            return
        if self.link.command(('home',)):
            self.clear_altura(seguridad=False)
            self.prox.set(False) # proximidad solo valida para esta orden
            self.neutral_seen=False
    def toggle_adjust(self):
        if self.jogframe.winfo_ismapped():
            self.jogframe.pack_forget()
        else:
            self.jogframe.pack(after=self.adjust,fill='x',padx=12,pady=3)
    def jog(self,dr):
        d=self.available()
        a=('J1','J2','Z').index(self.jaxis.get())
        if not d or not self.link or self.link.read()[3]!='MANUAL' or self.link.api.sid is None or not d['arm'] or not d['hold'] or d['busy'] or d['home'][a] or d['lim'] or not self.neutral_seen or not self.current_neutral:
            return
        # Explicit one-shot confirmation reused for proximity adjustment.
        if not self.prox.get():
            self.notice('Confirma cercania y camino libre antes de cada JOG.')
            return
        if self.link.command(('jog',a,dr)):
            self.prox.set(False)
            self.neutral_seen=False
    def read_pad(self):
        pygame.event.pump()
        if self.pad and not self.pad.attached():
            self.stop()
            self.pad.quit()
            self.pad=None
            self.prev={}
        if not self.pad:
            indices=[i for i in range(controller.get_count()) if controller.is_controller(i)]
            if len(indices)!=1:
                self.padlabel.config(text='MANDO: conecta un solo Xbox 360')
                return None
            self.pad=controller.Controller(indices[0])
            self.prev={k:bool(self.pad.get_button(v)) for k,v in BT.items()}
            self.neutral_seen=False
        a={k:normalized(self.pad.get_axis(v)) for k,v in AX.items()}
        b={k:bool(self.pad.get_button(v)) for k,v in BT.items()}
        edges={k for k in b if b[k] and not self.prev.get(k,True)}
        self.prev=b
        self.padlabel.config(text='MANDO: '+str(self.pad.name)[:42])
        return a,b,edges
    def tick(self):
        if self.closed:
            return
        try:
            p=self.read_pad()
            d=self.available()
            active=bool(self.link and (self.link.api.sid is not None or self.link.read()[3] in ('ARMANDO','RETIRADA','AUTO')))
            focused=self.root.focus_get() is not None and self.root.state()!='iconic'
            mode=self.link.read()[3] if self.link else 'BLOQUEADO'
            if not p or not focused or (active and not self.safety.get()):
                if active:
                    logging.warning("Interlock UI: mando=%s foco=%s seguridad=%s",bool(p),focused,self.safety.get())
                    self.stop()
                self.b_since=None
                self.current_neutral=False
                if self.link:
                    self.link.input(False,(0.,0.,0.))
                self.neutral_seen=False
            else:
                a,b,edges=p
                axes=(dz(a['LX']),dz(a['RX']),dz(a['LY']))
                neutral=not any(axes) and abs(a['RY'])<=DEAD and a['LT']<.2 and a['RT']<.2
                self.current_neutral = neutral
                # Require centered sticks after connect/home/stop and ignore input during homing.
                if mode in ('HOMING','AJUSTE','ARMANDO','AUTO','RETIRADA','NC_PAUSA','NC_LIBERADO'):
                    self.neutral_seen=False
                elif neutral:
                    self.neutral_seen=True
                if 'B' in edges and not b['BACK'] and mode!='AUTO':
                    self.b_since=None
                    if active and (not d or d['busy'] or mode!='MANUAL'):
                        self.stop()
                        self.notice('B en movimiento: STOP. Sujeta Z y pulsa B en reposo.')
                    elif d and d['hold'] and not d['busy'] and self.safety.get() and neutral and not any(b[k] for k in b if k!='B'):
                        self.b_since=time.monotonic()
                        self.notice('Manten B 1 segundo: liberar motores y perder HOME.')
                    else:
                        self.notice('B: requiere reposo, soporte Z confirmado y sticks neutros.')
                if self.b_since is not None:
                    if not b['B'] or not neutral or any(b[k] for k in b if k!='B') or not d or d['busy'] or not self.safety.get():
                        self.b_since=None
                    elif time.monotonic()-self.b_since>=1.0:
                        self.b_since=None
                        if self.link.request_release():
                            self.prox.set(False)
                            self.neutral_seen=False
                if 'BACK' in edges:
                    self.b_since=None
                    if active:
                        self.stop()
                    elif neutral and not any(b[k] for k in b if k!='BACK'):
                        self.toggle_arm()
                    edges=set()
                    axes=(0.,0.,0.)
                if 'A' in edges and neutral and not any(b[k] for k in b if k!='A'):
                    self.home()
                    axes=(0.,0.,0.)
                # Acciones discretas solo en reposo; BACK conserva prioridad.
                triggers=(a['LT']>.65,a['RT']>.65)
                if mode=='MANUAL' and neutral:
                    for button,name in [('X','home'),('LB','recogida'),('RB','entrega')]:
                        if button in edges and sum(b.values())==1:self.save_pose(name)
                    if 'Y' in edges and sum(b.values())==1:self.start_auto(False)
                    if 'START' in edges and sum(b.values())==1:self.start_auto(True)
                if mode=='MOVIENDO' and d and d['magnet'] and triggers[1] and not self.trigger_prev[1]:
                    self.stop()
                if mode=='MANUAL' and not any(axes) and not any(b.values()) and not all(triggers):
                    if triggers[0] and not self.trigger_prev[0]:self.set_magnet(True)
                    if triggers[1] and not self.trigger_prev[1]:self.set_magnet(False)
                self.trigger_prev=triggers
                permit=self.safety.get() and focused
                move=axes if d and (not d['magnet'] or d.get('magnetTravel')) and self.manual.get() and self.neutral_seen and mode not in ('HOMING','AJUSTE','ARMANDO','AUTO','RETIRADA') and not any(b.values()) and a['LT']<.2 and a['RT']<.2 else (0.,0.,0.)
                if any(move) and mode!='AUTO':
                    self.confirmar_auto.set(False);self.origen_auto=None
                if self.link:
                    # Solo se permite una retirada tras observar sticks centrados,
                    # confirmacion del contacto y solicitud de alejamiento.
                    if mode!=self.prev_nc_mode:
                        self.retreat_neutral=False
                        if mode=='NC_PAUSA':self.clear_altura()
                        self.prev_nc_mode=mode
                    if neutral and mode in ('BLOQUEADO','NC_PAUSA'):self.retreat_neutral=True
                    a_nc={1:0,2:1,4:2}.get(d.get('ncPausa') or d['lim']) if d else None
                    if mode=='NC_PAUSA':move=(0.,0.,0.)
                    if mode=='NC_LIBERADO':
                        # El hilo espera neutral real; los valores no neutros no se envian como velocidad.
                        move=(0.,0.,0.)
                        if neutral:self.manual.set(True)
                    retiro_axes=tuple(axes)
                    if mode=='RETIRADA':
                        move=retiro_axes if not any(b.values()) and a['LT']<.2 and a['RT']<.2 else (0.,0.,0.)
                    if d and d['physicalReady'] and permit and mode in ('BLOQUEADO','NC_PAUSA') and self.retreat_neutral and self.ncconfirm.get() and a_nc is not None and d['hold'] and not d['busy'] and ((mode=='NC_PAUSA' and d['control'] and d['arm']) or (not d['arm'] and not d['control'])) and retirada_solicitada(a_nc,retiro_axes,any(b.values()) or a['LT']>=.2 or a['RT']>=.2):
                        self.retreat_neutral=False;self.ncconfirm.set(False)
                        self.link.input(permit,retiro_axes)
                        self.link.command(('retreat',a_nc))
                        move=retiro_axes
                    self.link.input(permit,move,neutral=neutral and not any(b.values()))
            if self.link:
                d,t,note,mode,fail=self.link.read()
                fresh=d and time.monotonic()-t<1.4 and not fail
                self.state.config(text=('CONECTADO | '+mode) if fresh else 'SIN TELEMETRIA VIGENTE',fg=GREEN if fresh else WARN)
                if fail or time.monotonic()>=self.notice_until:
                    self.msg.config(text=(d.get('commissionReason','PUESTA EN MARCHA FISICA BLOQUEADA') if fresh and not d['physicalReady'] else note))
                if note!=self.last_note and note.startswith('DESENERGIZADO |'):
                    self.safety.set(False)
                    self.prox.set(False)
                    self.manual.set(False)
                    self.clear_altura()
                    self.neutral_seen=False
                self.last_note=note
                if fail or not self.link.thread.is_alive():
                    self.conn.config(text='CONECTAR')
                    self.safety.set(False)
                    self.prox.set(False)
                    self.manual.set(False)
                    self.clear_altura()
                if fresh:
                    if self.memory.range_centi!=tuple(d['rangeCenti']):
                        self.memory.configure(d['rangeCenti']);self.show_memory();self.clear_altura()
                    if not all(d['home']) and self.origen_auto is not None:self.clear_altura()
                    if (self.origen_auto is not None and mode=='MANUAL' and not d['busy']
                            and self.origen_auto!=(d['bootId'],tuple(d['pos']),tuple(d['rangeCenti']))):
                        self.clear_altura(seguridad=False)
                    self.flags.config(text=('ARMADO' if d['arm'] else 'DESARMADO')+' | '+('SUJECION ACTIVA' if d['hold'] else 'SIN SUJECION'))
                    self.nc.config(text='NC: '+' / '.join(n+(' ABIERTO' if d['lim']&(1<<i) else (' PAUSA' if d.get('ncPausa',0)&(1<<i) else ' OK')) for i,n in enumerate(('J1','J2','Z'))),fg=WARN if d['lim'] else GREEN)
                    self.refs.config(text='HOME: '+' / '.join(n+(' OK' if d['home'][i] else ' NO') for i,n in enumerate(('J1','J2','Z'))))
                    self.local.config(text='LOCAL / LIMITE: '+' / '.join((f'{v:.1f}' if d['home'][i] else '--')+f'/{d["rangeCenti"][i]/100:g}' for i,v in enumerate(d['local'])))
                    self.temp.config(text=f"ESP32: {d.get('temp')} C | Max: {d.get('maxTemp')} C")
                    plazo=d.get('magnetTravelMs',0)
                    modo_iman='CONTINUO VERIFICADO' if d.get('magnetContinuous') else (f'MAX {plazo/1000:g} s' if plazo else 'MAX_ON_MS=0 / NO AUTORIZADO')
                    auto_ok=d['autoReady'] and d['physicalReady'] and (not self.auto_iman.get() or ((plazo>0 or d.get('magnetContinuous')) and d['magnetReady']))
                    self.maglabel.config(text=f"IMAN: {'ON' if d['magnet'] else 'OFF'} ({modo_iman}) | AUTO: {'LISTO' if auto_ok else 'BLOQUEADO'} | API {d['apiRev']} | RESET {d['resetReason']}")
                else:
                    if self.origen_auto is not None:self.clear_altura()
                    self.flags.config(text='ARMADO / SUJECION: desconocidos')
                    self.nc.config(text='NC: --')
                    self.refs.config(text='HOME: --')
                    self.local.config(text='LOCAL: --')
                    self.temp.config(text='ESP32: --')
                    self.maglabel.config(text='IMAN / AUTO: SIN TELEMETRIA')
                if time.monotonic()-self.last_draw>.40:
                    view=d if fresh else None
                    key=(tuple(view['local']),view.get('ncPausa'),view.get('ncRevision')) if view and all(view['home']) and view['hold'] and view['valid'] and (not view['lim'] or view.get('ncPausa')) and not view['term'] else None
                    if key!=self.last_state:
                        self.draw(view)
                        self.last_state=key
                    self.last_draw=time.monotonic()
        except Exception as e:
            logging.exception('Excepcion en interfaz/mando')
            self.stop()
            self.msg.config(text='BLOQUEADO: '+str(e)[:100])
            if self.link:
                self.link.input(False,(0.,0.,0.))
        self.root.after(35,self.tick)
    def draw(self,d):
        valid=d and all(d['home']) and d['hold'] and d['valid'] and (not d['lim'] or d.get('ncPausa')) and not d['term']
        if valid:
            p1,p2=pose(d['local'],self.cfg)
            z=p2[2]
            p0=(0,0,z)
            for obj,pts in zip(self.lines,[(p0,p1),(p1,p2),(p2,(p2[0],p2[1],0))]):
                obj.set_data_3d(*zip(*pts))
            self.joints.set_data_3d(*zip(p0,p1))
            self.tip.set_data_3d([p2[0]],[p2[1]],[z])
            self.xyz.config(text=f'XYZ: {p2[0]:.2f} / {p2[1]:.2f} / {z:.2f} mm')
            self.ax.set_title('POSICION ESTIMADA | REVISAR HOME' if d.get('ncRevision') else 'POSICION ESTIMADA | 45',color=WARN if d.get('ncRevision') else GREEN)
        else:
            for obj in self.lines+[self.joints,self.tip]:
                obj.set_data_3d([],[],[])
            self.xyz.config(text='XYZ: SIN REFERENCIA VIGENTE')
            self.ax.set_title('SIN POSICION VALIDA',color=WARN)
        self.canvas.draw_idle()
    def close(self):
        self.closed=True
        self.stop()
        if self.link:
            self.link.end.set()
        self.root.title('SCARA | cerrando control')
        def finish():
            if self.link and self.link.thread.is_alive():
                self.root.after(100,finish)
                return
            if self.pad:
                self.pad.quit()
            controller.quit()
            pygame.quit()
            self.root.destroy()
        finish()

if __name__=='__main__':
    root=tk.Tk()
    App(root)
    root.mainloop()
