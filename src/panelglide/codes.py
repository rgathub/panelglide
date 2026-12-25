"""One form for the languages and ISBNs that files write in several."""
import re

# The languages with a code of two letters, by their codes of three
_LONG = """aar aa abk ab afr af aka ak alb sq amh am ara ar arg an arm hy asm as ava av ave ae aym ay aze az bak ba bam bm baq eu bel be ben bn bis bi
bos bs bre br bul bg bur my cat ca cha ch che ce chi zh chu cu chv cv cor kw cos co cre cr cze cs dan da div dv dut nl dzo dz eng en epo eo est et ewe ee
fao fo fij fj fin fi fre fr fry fy ful ff geo ka ger de gla gd gle ga glg gl glv gv gre el grn gn guj gu hat ht hau ha heb he her hz hin hi hmo ho hrv hr
hun hu ibo ig ice is ido io iii ii iku iu ile ie ina ia ind id ipk ik ita it jav jv jpn ja kal kl kan kn kas ks kau kr kaz kk khm km kik ki kin rw kir ky
kom kv kon kg kor ko kua kj kur ku lao lo lat la lav lv lim li lin ln lit lt ltz lb lub lu lug lg mac mk mah mh mal ml mao mi mar mr may ms mlg mg mlt mt
mon mn nau na nav nv nbl nr nde nd ndo ng nep ne nno nn nob nb nor no nya ny oci oc oji oj ori or orm om oss os pan pa per fa pli pi pol pl por pt pus ps
que qu roh rm rum ro run rn rus ru sag sg san sa sin si slo sk slv sl sme se smo sm sna sn snd sd som so sot st spa es srd sc srp sr ssw ss sun su swa sw
swe sv tah ty tam ta tat tt tel te tgk tg tgl tl tha th tib bo tir ti ton to tsn tn tso ts tuk tk tur tr twi tw uig ug ukr uk urd ur uzb uz ven ve vie vi
vol vo wel cy wln wa wol wo xho xh yid yi yor yo zha za zho zh zul zu sqi sq hye hy eus eu mya my ces cs nld nl fra fr kat ka deu de ell el isl is mkd mk
mri mi msa ms fas fa ron ro slk sk bod bo cym cy""".split()
LONG = dict(zip(_LONG[::2], _LONG[1::2]))
NONE = {"und", "zxx", "mul", "mis"}


def language(text):
    """"en" for "eng", "en-US" and the like. Nothing if it is no code."""
    found = re.fullmatch(r"([a-z]{2,3})(?:[-_][a-z0-9_-]*)?", (text or "").strip().lower())
    code = LONG.get(found[1], found[1]) if found else ""
    return "" if code in NONE else code


def isbn(text):
    """The number alone, or nothing if it is not one: the last digit tells."""
    number = re.sub(r"[\s-]", "", re.sub(r"^\s*(urn:)?isbn(-1[03])?:?", "", text or "", flags=re.I)).upper()
    if re.fullmatch("[0-9]{13}", number):
        return number if number[:3] in ("978", "979") and sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(number)) % 10 == 0 else ""
    if re.fullmatch("[0-9]{9}[0-9X]", number):
        return number if sum((10 if d == "X" else int(d)) * (10 - i) for i, d in enumerate(number)) % 11 == 0 else ""
    return ""
