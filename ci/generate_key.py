"""Run in a trusted environment. Never commit the private key or paste it in chat."""
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as S
from pathlib import Path
import os
key=Ed25519PrivateKey.generate()
path=Path.home()/'afs-signing-private.hex'
fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f:f.write(key.private_bytes(S.Encoding.Raw,S.PrivateFormat.Raw,S.NoEncryption()).hex()+'\n')
print('AFS_PUBLIC_KEY =',key.public_key().public_bytes(S.Encoding.Raw,S.PublicFormat.Raw).hex())
print('Clave privada guardada fuera del repositorio:',path)
