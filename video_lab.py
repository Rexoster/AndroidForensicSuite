"""Local video derivatives, bounded execution and evidence provenance. No in-place repair."""
import json, os, subprocess, tempfile, time
from pathlib import Path
import engine as E
import multimedia as M

MAX_OUTPUT=1024**3
MAX_LOG=4*1024**2


def run(cmd, cancel=None, timeout=120, output=None, cap=MAX_OUTPUT):
    E.check(cancel)
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,shell=False)
        t=time.monotonic()
        try:
            while True:
                E.check(cancel)
                if time.monotonic()-t>timeout: raise TimeoutError('Tiempo límite del motor multimedia.')
                if any(os.fstat(f.fileno()).st_size>MAX_LOG for f in (stdout,stderr)): raise ValueError('Salida de diagnóstico excesiva.')
                if output and output.exists() and output.stat().st_size>=cap: raise ValueError('Límite de tamaño alcanzado; resultado no validado.')
                if p.poll() is not None: break
                time.sleep(.05)
            stdout.seek(0); stderr.seek(0)
            return p.returncode,stdout.read(MAX_LOG).decode('utf-8','replace'),stderr.read(MAX_LOG).decode('utf-8','replace')
        finally:
            if p.poll() is None: p.kill(); p.wait()


def ffargs(config):
    return [M.executable(config),'-hide_banner','-loglevel','warning','-nostdin','-max_alloc','134217728','-threads','1']


def probe(p,config,cancel=None):
    cmd=[M.executable(config,'ffprobe'),'-v','error','-max_alloc','134217728',*M.input_args(p),'-show_entries','format=duration,size,format_name:stream=index,codec_type,codec_name,width,height,duration,sample_rate,channels','-of','json']
    code,out,err=run(cmd,cancel,30)
    if code: return {'legible':False,'error':err[-4000:]}
    data=json.loads(out); data['legible']=bool(data.get('streams')); return data


def diagnose(root,relative,config,cancel=None):
    p=M.source_video(root,relative)
    return probe(p,config,cancel)


def derive(root,relative,output,config,operation='remux',cancel=None):
    """Creates a new case OUTSIDE source tree; only verified derivatives are published."""
    if operation not in ('remux','audio','transcode'): raise ValueError('Operación no reconocida.')
    root=Path(root).resolve(strict=True); p=M.source_video(root,relative)
    E.separate(root,output); E.check(cancel)
    case=E.new_case(output,'laboratorio_'+operation,p)
    report={'operacion':operation,'origen':str(p),'advertencia':'Derivado, no evidencia original. Puede omitir datos dañados. No demuestra eliminación ni recupera bytes ausentes.', 'recodificado':operation=='transcode'}
    part=case/('provisional.mkv' if operation!='audio' else 'provisional.wav')
    result=case/('video_derivado.mkv' if operation!='audio' else 'audio_derivado.wav')
    try:
        initial=E.sha256(p,cancel); report['sha256_origen_inicial']=initial
        report['diagnostico_origen']=probe(p,config,cancel)
        if operation=='transcode':
            # Derived audiovisual content: no artificial frame interpolation. Rescale only if needed.
            args=['-map','0:v:0','-map','0:a?','-c:v','mpeg4','-q:v','3','-threads','1','-fps_mode','passthrough','-c:a','pcm_s16le','-f','matroska']
        elif operation=='remux': args=['-map','0:v:0','-map','0:a?','-c','copy','-f','matroska']
        else: args=['-map','0:a:0','-vn','-c:a','pcm_s16le','-f','wav']
        cmd=[*ffargs(config),'-fflags','+discardcorrupt',*M.input_args(p),'-map_metadata','-1','-map_chapters','-1',*args,'-fs',str(MAX_OUTPUT),'-n',str(part)]
        code,_,err=run(cmd,cancel,120,part); report['codigo_motor']=code; report['avisos_motor']=err[-16000:]
        if code or not part.exists() or not part.stat().st_size: raise ValueError('No se obtuvo un derivado utilizable; consulta los avisos.')
        demux='matroska' if operation!='audio' else 'wav'
        # Strict full decode within time limit; this validates only the derivative, not original completeness.
        checkcmd=[*ffargs(config),'-progress','pipe:1','-nostats','-xerror','-protocol_whitelist','file','-f',demux,'-i',str(part),'-map','0:v?' if operation!='audio' else '0:a:0']
        if operation!='audio': checkcmd+=['-map','0:a?']
        checkcmd+=['-sn','-dn','-f','null','-']
        valid,progress,errors=run(checkcmd,cancel,120); report['codigo_validacion']=valid; report['avisos_validacion']=errors[-16000:]
        counters={}
        for line in progress.splitlines():
            if '=' in line:
                k,v=line.split('=',1); counters[k]=v.strip()
        try: positive=int(counters.get('frame' if operation!='audio' else 'out_time_us','0'))>0
        except ValueError: positive=False
        if valid or not positive: raise ValueError('El derivado no superó la decodificación estricta o está vacío.')
        report['validacion_progreso']={k:counters[k] for k in ('frame','out_time_us') if k in counters}
        if operation!='audio':
            report['diagnostico_derivado']=probe(part,config,cancel)
            if not report['diagnostico_derivado'].get('legible'): raise ValueError('No se reconoció el contenedor derivado.')
        final=E.sha256(p,cancel); report['sha256_origen_final']=final
        if initial!=final: raise ValueError('El origen cambió durante el análisis.')
        report['sha256_derivado']=E.sha256(part,cancel); report['bytes_derivado']=part.stat().st_size
        part.rename(result); report['archivo']=result.name; report['estado']='derivado_decodificable_integridad_origen_verificada'
        E.end_case(case,'completo')
    except E.Cancelled:
        report['estado']='cancelado'; E.end_case(case,'cancelado')
    except Exception as exc:
        report['estado']='error'; report['error']=str(exc); E.end_case(case,'error',error=str(exc))
    finally:
        if part.exists(): part.unlink()
        E.jsonwrite(case/'laboratorio.json',report)
    return case,report


def repair_auto(root,relative,output,config,cancel=None):
    """Try lossless remux, then recode readable content; keep attempt reports."""
    root=Path(root).resolve(strict=True); p=M.source_video(root,relative)
    E.separate(root,output); E.check(cancel)
    case=E.new_case(output,'reparacion_automatica',p)
    report={'estado':'en_proceso','origen':str(p),'intentos':[], 'nota':'Los derivados no reconstruyen bytes ausentes ni prueban que un video esté completo.'}
    try:
        initial=E.sha256(p,cancel); report['sha256_origen']=initial
        for operation in ('remux','transcode'):
            E.check(cancel)
            if E.sha256(p,cancel)!=initial: raise ValueError('El origen cambió entre intentos.')
            attempt,data=derive(root,relative,case,config,operation,cancel)
            report['intentos'].append({'operacion':operation,'carpeta':attempt.name,'estado':data['estado'],'error':data.get('error')})
            if data['estado']=='cancelado': raise E.Cancelled()
            if E.sha256(p,cancel)!=initial: raise ValueError('El origen cambió durante los intentos.')
            if data['estado']=='derivado_decodificable_integridad_origen_verificada':
                report.update(estado=data['estado'],metodo=operation,archivo=str(Path(attempt.name)/data['archivo']),sha256_derivado=data['sha256_derivado'],recodificado=data['recodificado'])
                E.end_case(case,'completo',origen_sin_cambios=True); break
        else:
            report['estado']='sin_derivado_validado'; E.end_case(case,'error',error='Ningún intento obtuvo un derivado validado.')
    except E.Cancelled:
        report['estado']='cancelado'; E.end_case(case,'cancelado')
    except Exception as exc:
        report.update(estado='error',error=str(exc)); E.end_case(case,'error',error=str(exc))
    E.jsonwrite(case/'reparacion_automatica.json',report)
    return case,report
