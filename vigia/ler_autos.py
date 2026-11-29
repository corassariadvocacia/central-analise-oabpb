import fitz, sys, glob, re, os
pasta = sys.argv[1]
padroes = sys.argv[2:]
for pad in padroes:
    for f in sorted(glob.glob(os.path.join(pasta, pad))):
        d = fitz.open(f)
        t = '\n'.join(p.get_text() for p in d)
        t = re.sub(r'\d{3}\.\d{3}\.\d{3}-\d{2}', '[cpf]', t)
        print('=====', os.path.basename(f), len(d), 'pag', len(t), 'chars')
        print(t[:4500])
