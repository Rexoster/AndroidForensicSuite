"""Streaming statistics of local case files; counts are not claims of deleted files."""
from collections import Counter
from pathlib import Path
import evidence, engine as E

def summarize(root,cancel=None):
    counts=Counter(); sizes=Counter()
    for _,n,kind in evidence.iter_files(root):
        E.check(cancel); counts[kind]+=1; sizes[kind]+=n
    return {'archivos':sum(counts.values()),'bytes':sum(sizes.values()),'categorias':dict(counts),'bytes_por_categoria':dict(sizes),'nota':'Archivos presentes en carpeta, incluidos reportes y derivados; no equivale a archivos eliminados recuperados.'}
