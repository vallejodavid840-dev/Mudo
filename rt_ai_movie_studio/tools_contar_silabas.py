import re, sys, unicodedata
STR="aeoáéóàèò"; WEAK="iuüíú"; VOW="aeiouáéíóúü"
def nsyl_word(w):
    """sílabas fonéticas de una palabra (sin sinalefa entre palabras) + posición del acento aprox."""
    w=w.lower()
    if w in ("y","e","o","u","a"): return [w if w!="y" else "i"]
    w=re.sub(r"^h","",w); w=re.sub(r"(?<=[^a-z])h","",w) if False else w.replace("h","")
    w=re.sub(r"qu([eiéí])",r"k\1",w); w=re.sub(r"gu([eiéí])",r"g\1",w)
    # grupos vocálicos
    groups=re.findall(r"[aeiouáéíóúü]+|[^aeiouáéíóúü]+",w)
    n=0; stress_idx=None; syl=[]
    for g in groups:
        if g[0] in VOW:
            # dividir hiato: dos fuertes juntas, o débil acentuada junto a fuerte
            cur=g[0]; parts=[]
            for ch in g[1:]:
                p=cur[-1]
                hiato=(p in "aeoáéó" and ch in "aeoáéó") or (p in "íú" and ch in "aeoáéóiu") or (ch in "íú" and p in "aeoáéóiu")
                if hiato: parts.append(cur); cur=ch
                else: cur+=ch
            parts.append(cur)
            syl+=parts
    return syl
def stress(syl,word):
    for i,s in enumerate(syl):
        if re.search("[áéíóú]",s): return i
    w=word.lower()
    if len(syl)==1: return 0
    if re.search(r"[aeiouns]$",w): return len(syl)-2
    return len(syl)-1
def line_count(line):
    words=re.findall(r"[a-záéíóúüñ]+",line.lower())
    if not words: return 0,""
    sy=[];  total=0; prev_vowel_end=False
    for i,w in enumerate(words):
        s=nsyl_word(w)
        if not s: continue
        cnt=len(s)
        starts_v = w=="y" or w[0] in VOW or (w[0]=="h" and len(w)>1 and w[1] in VOW)
        if prev_vowel_end and starts_v: cnt-=1  # sinalefa
        total+=cnt
        last=w[-1]; prev_vowel_end = last in VOW or last=="y"
        lastw=(w,s)
    s=lastw[1]; st=stress(s,lastw[0]); pos=len(s)-1-st
    metric=total
    return metric,("aguda" if pos==0 else "esdrújula" if pos>=2 else "llana")
if __name__=="__main__":
    for l in sys.stdin:
        l=l.rstrip("\n")
        if not l.strip() or l.startswith("["): print(l); continue
        m,t=line_count(l); print(f"{m:2d} {t[:3]}  {l}")
