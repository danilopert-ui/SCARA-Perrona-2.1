"""Cliente HTTP de 41. Un solo propietario de la sesion; sin reenvio de consignas."""
import ipaddress
import json
import logging
import time
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class API:
    def __init__(self, ip):
        self.base = 'http://' + str(ipaddress.IPv4Address(ip))
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.sid = None
        self.last_beat = 0.0
        self.vel_seq = 0
        self.write_ready = False
        self.boot_id = None
        self.range_centi = None
    def request(self, path, data=None, timeout=None):
        if data is not None and not self.write_ready:
            raise RuntimeError("API en solo lectura: permiso fisico no vigente")
        req = Request(self.base + path, data=None if data is None else urlencode(data).encode('ascii'),
                      headers={'Cache-Control':'no-cache'}, method='GET' if data is None else 'POST')
        start=time.monotonic()
        try:
            with self.opener.open(req, timeout=timeout if timeout is not None else (.75 if path=='/status' else .85)) as r:
                raw = r.read(16385)
                if len(raw)>16384:
                    raise RuntimeError('Respuesta excesiva')
                if time.monotonic()-start>.45:
                    logging.warning('HTTP %s lento: %.0f ms',path,(time.monotonic()-start)*1000)
                return raw.decode('utf8')
        except HTTPError as e:
            try:
                body=e.read(2048).decode('utf8',errors='replace')
            except Exception:
                body='(cuerpo no disponible)'
            logging.error('HTTP %s codigo=%s cuerpo=%s',path,e.code,body)
            raise RuntimeError(f'HTTP {e.code}: {body}') from e
        except Exception:
            logging.exception('HTTP %s fallo tras %.0f ms',path,(time.monotonic()-start)*1000)
            raise
    def status(self, timeout=None):
        self.write_ready=False
        d=self.decode(self.request('/status',timeout=timeout))
        self._verificar_arranque(d)
        self.write_ready=d['apiRev']==450 and d['physicalReady']
        return d
    def exchange(self, timeout=None):
        if self.sid is None:
            raise RuntimeError('Sin sesion')
        start=time.monotonic()
        d=self.decode(self.request('/exchange',{'sid':self.sid},timeout=timeout))
        self._verificar_arranque(d)
        if not d['control']:
            raise RuntimeError('Sesion sin vigencia: '+str(d.get('msg'))+' | primerFallo='+str(d.get('primerFallo')))
        self.last_beat=start
        return d
    def velocity(self, state, axes):
        """Enviar la consigna mas reciente, ya filtrada; nunca repetirla."""
        if self.sid is None or not state['physicalReady']:
            raise RuntimeError('Movimiento fisico no autorizado')
        self.vel_seq += 1
        values = {k: 1000 + round(max(-1., min(1., v)) * 1000)
                  for k, v in zip(('j1', 'j2', 'z'), axes)}
        start = time.monotonic()
        d = self.decode(self.request('/velocity', {
            'sid': self.sid, 'g': state['g'], 'seq': self.vel_seq, **values
        }, timeout=.32))
        self._verificar_arranque(d)
        if not d['control'] or not d['arm'] or not d['hold']:
            raise RuntimeError('Permiso de velocidad perdido: ' + str(d.get('msg')))
        self.last_beat = start
        return d

    def _verificar_arranque(self,d):
        """Un token nunca se traslada a otro arranque del ESP32."""
        boot=d.get('bootId')
        if self.sid is not None and (d['apiRev']!=450 or boot!=self.boot_id or tuple(d.get('rangeCenti',()))!=self.range_centi or not d['physicalReady']):
            self.write_ready=False
            raise RuntimeError('Arranque o permiso cambiado; no rearmar')
        self.boot_id=boot
        self.range_centi=tuple(d.get('rangeCenti',()))

    @staticmethod
    def decode(raw):
        d=json.loads(raw)
        if d.get('apiRev') not in (334,370,380,390,400,410,420,430,440,450) or type(d.get('uptimeMs')) is not int or type(d.get('resetReason')) is not int:
            raise RuntimeError('Firmware incompatible con 45')
        # Versiones anteriores se aceptan exclusivamente para lectura.
        d.setdefault('magnetContinuous', False)
        if type(d['magnetContinuous']) is not bool:
            raise RuntimeError('Modo continuo de iman incompatible')
        if d['apiRev']!=450:
            d.update(physicalReady=False, magnetReady=False, autoReady=False, magnet=False, magnetContinuous=False)
            if d['apiRev'] not in (400,410,420,430,440):d['rangeCenti']=[3000]*3
            else:
                from plan_fisico import limits
                limits(d.get('rangeCenti'))
        else:
            if d.get('autoDryOnly') is not True or type(d.get('magnetTestMs')) is not int or d['magnetTestMs']!=1000:
                raise RuntimeError('Modo de ensayo incompatible')
            r=d.get('rangeCenti')
            if not isinstance(r,list) or len(r)!=3 or any(type(x) is not int or not lo<=x<=cap for x,lo,cap in zip(r,(8,12,1),(32000,32000,25000))):
                raise RuntimeError('Limites fisicos incompatibles')
            if type(d.get('bootId')) is not int or not 1<=d['bootId']<=4294967295:
                raise RuntimeError('Identificador de arranque incompatible')
            if not isinstance(d.get('commissionReason'),str):
                raise RuntimeError('Motivo de comision ausente')
            if type(d.get('magnetTravelMs')) is not int or not 0<=d['magnetTravelMs']<=180000 or type(d.get('magnetTravel')) is not bool:
                raise RuntimeError('Configuracion de iman incompatible')
            if d['magnetTravel'] and (not (d['magnetTravelMs'] or d['magnetContinuous']) or d.get('magnet') is not True):
                raise RuntimeError('Modo de iman incoherente')
            if d.get('magnet') is True and (d.get('magnetReady') is not True or d.get('physicalReady') is not True or (d.get('busy') is not False and not d['magnetTravel'])):
                raise RuntimeError('Iman incompatible con estado del ensayo')
            if d['resetReason']!=1 and d.get('physicalReady') is not False:
                raise RuntimeError('Permiso incoherente con el motivo de reinicio')
        if d['apiRev']==450:
            if type(d.get('ncPausa')) is not int or d['ncPausa'] not in (0,1,2,4) or type(d.get('ncRevision')) is not bool:
                raise RuntimeError('Estado NC incompatible')
        else:
            d.update(ncPausa=0,ncRevision=False)
        for k in ('arm','hold','busy','term','valid','control','physicalReady','velActive','magnetReady','autoReady','magnet'):
            if type(d.get(k)) is not bool:
                raise RuntimeError('Estado incompatible: '+k)
        for k in ('lim','g'):
            if type(d.get(k)) is not int:
                raise RuntimeError('Estado incompatible: '+k)
        if not 0<=d['g']<=4294967295 or not 0<=d['lim']<=7:
            raise RuntimeError('Estado fuera de rango')
        if not isinstance(d.get('home'),list) or len(d['home'])!=3 or any(type(x) is not bool for x in d['home']):
            raise RuntimeError('HOME incompatible')
        if not isinstance(d.get('pos'),list) or len(d['pos'])!=3 or any(type(x) is not int for x in d['pos']):
            raise RuntimeError('Pulsos incompatibles')
        return d
    def acquire(self, confirmado=False):
        # Solo tras una confirmacion deliberada de las condiciones de comision.
        if confirmado is not True or not self.write_ready or self.boot_id is None:
            raise RuntimeError('Comision no confirmada')
        sid=int(self.request('/control',{'boot':self.boot_id,'commission':1}))
        if not 1<=sid<=4294967295:
            raise RuntimeError('Sesion invalida')
        self.sid=sid
        self.beat(force=True)
    def beat(self,force=False):
        if self.sid is None:
            raise RuntimeError('Sin sesion')
        if force or time.monotonic()-self.last_beat>=0.35:
            self.request('/heartbeat',{'sid':self.sid})
            self.last_beat=time.monotonic()
    def order(self,path,d,extra=None):
        return self.request(path,{'sid':self.sid,'g':d['g'],**(extra or {})})
    def release(self):
        sid=self.sid or 0
        self.sid=None
        return self.request('/release',{'sid':sid})
    def stop(self):
        if self.sid is not None:
            sid=self.sid
            self.sid=None
            return self.request('/stop',{'sid':sid})
