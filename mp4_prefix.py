"""Rescue complete, consecutive fMP4 boxes in one user-supplied local video copy.
No guessed header, arbitrary block matching, decryption or invented bytes.
"""
import struct
from pathlib import Path
import engine as E
import evidence
import fragment_lab as F
import video_lab as V

MAX_BYTES=F.LIMIT
MAX_FRAGMENTS=4096


def box_at(f,pos,end):
    if end-pos<8: raise ValueError('Cabecera incompleta')
    f.seek(pos); data=f.read(8)
    if len(data)!=8: raise ValueError('Cabecera incompleta')
    size,kind=struct.unpack('>I4s',data); header=8
    if size==1:
        raw=f.read(8)
        if len(raw)!=8: raise ValueError('Cabecera extendida incompleta')
        size=int.from_bytes(raw,'big'); header=16
    if size<header or size>end-pos: raise ValueError('Caja incompleta o tamaño indeterminado')
    return kind,pos+size


def plan(f,size,cancel=None):
    if not 8<=size<=MAX_BYTES: raise ValueError('Se admite una copia MP4 de hasta 1 GiB.')
    kind,pos=box_at(f,0,size)
    if kind!=b'ftyp': raise ValueError('Se requiere ftyp original al inicio.')
    kind,end=box_at(f,pos,size)
    if kind!=b'moov': raise ValueError('Se requiere moov original antes de los fragmentos.')
    F.inspect_range(f,0,end,True)
    init_end=end; pos=end; segments=[]; reason='fin_archivo'
    while pos<size:
        E.check(cancel)
        if len(segments)>=MAX_FRAGMENTS: reason='limite_fragmentos'; break
        try:
            kind,moof_end=box_at(f,pos,size)
            if kind==b'mfra': reason='indice_final_omitido'; break
            if kind!=b'moof': reason='caja_no_admitida'; break
            kind,mdat_end=box_at(f,moof_end,size)
            if kind!=b'mdat': reason='mdat_no_contiguo'; break
            seq=F.inspect_range(f,pos,mdat_end)
            if segments and seq!=segments[-1]['secuencia']+1: reason='secuencia_no_consecutiva'; break
        except ValueError as exc:
            reason='fragmento_no_validado: '+str(exc); break
        segments.append({'secuencia':seq,'offset':pos,'bytes':mdat_end-pos}); pos=mdat_end
    if not segments: raise ValueError('No se encontró ningún segmento completo y compatible: '+reason)
    return {'bytes_originales':size,'bytes_cabecera':init_end,'bytes_derivado':pos,'bytes_omitidos':size-pos,'fragmentos':segments,'motivo_fin':reason}


def rescue(source,output,config=None,cancel=None,log=print):
    src=Path(source).absolute(); p=evidence.local_file(src.parent,src.name)
    if p.suffix.lower() not in ('.mp4','.mov','.m4v','.3gp'): raise ValueError('Selecciona una copia de video ISO BMFF.')
    E.separate(p,output); E.check(cancel)
    case=E.new_case(output,'rescate_prefijo_mp4',p); temp=case/'provisional.mp4'
    report={'estado':'en_proceso','advertencia':'Prefijo de una copia local, no prueba de borrado ni de recuperación completa. No se inventan bytes.'}
    try:
        initial=E.sha256(p,cancel); report['sha256_origen_inicial']=initial
        with p.open('rb') as f:
            report.update(plan(f,p.stat().st_size,cancel))
            digest=E.copy_range(f,0,report['bytes_derivado'],temp,cancel)
        cmd=[*V.ffargs(config),'-xerror','-progress','pipe:1','-nostats','-protocol_whitelist','file','-f','mov','-i',str(temp),'-map','0:v:0','-map','0:a?','-sn','-dn','-f','null','-']
        code,progress,err=V.run(cmd,cancel,120)
        report['avisos']=err[-16000:]
        frames=[int(line[6:]) for line in progress.splitlines() if line.startswith('frame=') and line[6:].strip().isdigit()]
        if code or not frames or max(frames)<1: raise ValueError('El prefijo no superó la decodificación estricta.')
        final=E.sha256(p,cancel); report['sha256_origen_final']=final
        if final!=initial or E.sha256(temp,cancel)!=digest: raise ValueError('La integridad del origen o del derivado cambió.')
        temp.rename(case/'video_rescatado.mp4'); report.update(estado='derivado_decodificable',archivo='video_rescatado.mp4',sha256=digest,fotogramas=max(frames)); E.end_case(case,'completo'); log(f"Segmentos válidos: {len(report['fragmentos'])}; bytes omitidos: {report['bytes_omitidos']}")
    except E.Cancelled: report['estado']='cancelado'; E.end_case(case,'cancelado')
    except Exception as exc: report.update(estado='error',error=str(exc)); E.end_case(case,'error',error=str(exc)); log(str(exc))
    finally: temp.unlink(missing_ok=True); E.jsonwrite(case/'rescate_mp4.json',report)
    return case
