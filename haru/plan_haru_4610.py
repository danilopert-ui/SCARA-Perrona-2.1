"""Prioridad Z ascendente antes de J2, solo barridos confirmados sin pieza."""
from collections import deque
import logging
import plan_haru_469 as previous
import plan_fisico as base

_p = previous._p
_axes = previous._axes
altura_fase = previous.altura_fase
estimar_iman_ms = previous.estimar_iman_ms


def priorizar_z(origin, route, poses, permitir=True):
    """Intercambia J2->Z ascendente o J2->J1+Z ascendente adyacentes.
    Nunca atraviesa eventos ni poses guardadas. Z negativo hacia abajo.
    No agrega movimientos; nueva trayectoria requiere confirmar barrido.
    """
    phases=list(route)
    if not permitir:
        return deque(phases)
    try:
        protected={_p(origin)} | {_p(p) for p in poses.values()}
    except (TypeError, ValueError, AttributeError):
        logging.warning('46.10: formato de poses desconocido; conservar orden Z')
        return deque(phases)
    cur=_p(origin); out=deque(); i=0
    while i<len(phases):
        kind,val=phases[i]
        if kind!='move':
            out.append((kind,val)); i+=1; continue
        a=_p(val)
        if (_axes(cur,a)==(1,) and a not in protected and i+1<len(phases)
                and phases[i+1][0]=='move'):
            b=_p(phases[i+1][1])
            if _axes(a,b) in ((2,),(0,2)) and b[2]>a[2]:
                mid=(b[0],cur[1],b[2])
                out.extend((('move',mid),('move',b)))
                logging.info('46.10 Z->J2: %s -> %s -> %s (antes %s)',cur,mid,b,a)
                cur=b; i+=2; continue
        out.append((kind,a)); cur=a; i+=1
    return out


def rutina_automatica(origin,poses,complete,range_centi,iman=False):
    original=base.rutina_automatica(origin,poses,complete,range_centi,iman=iman)
    route=previous.adaptar_ruta(origin,original)
    # Z prioritario antes de considerar J1. Con iman mantener orden anterior.
    route=priorizar_z(origin,route,poses,permitir=not iman)
    route=previous.priorizar_j1(origin,route,poses,permitir=previous.PRIORIZAR_J1 and not iman)
    cur=_p(origin)
    for kind,val in route:
        if kind=='move':
            target=_p(val); axes=_axes(cur,target)
            if 1 in axes and len(axes)!=1:
                raise ValueError('46.10: fase ilegal; J2 debe moverse solo')
            cur=target
    logging.info('46.10 %s origen=%s fases=%s','START' if complete else 'Y',tuple(origin),list(route))
    return route


def resumen_ruta(origin,route):
    return '46.10 Z prioritario: '+previous.resumen_ruta(origin,route).split(': ',1)[-1]
