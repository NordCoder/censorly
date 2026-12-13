"""MediaWiki Action API, bounded article extraction and fixed revision."""

from html.parser import HTMLParser
import json
import re
from urllib.parse import urlencode
from urllib.request import Request,urlopen

from .model import Article

MAX_RESPONSE=8*1024*1024
VOID=frozenset("area base br col embed hr img input link meta param source track wbr".split())
BLOCK=frozenset("table figure script style sup math ul ol dl aside nav audio video".split())
BLOCK_CLASSES=frozenset({"reference","mw-ref","mw-editsection","noprint","hatnote",
                        "infobox","navbox","metadata","shortdescription","ambox","thumb",
                        "reflist","gallery","mw-empty-elt","coordinates"})


class LeadParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]
        self.paragraphs=[]
        self.blocks=[]
        self.current=None
        self.current_tag=None

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        classes=set((attrs.get("class") or "").split())
        blocked=tag in BLOCK or bool(classes & BLOCK_CLASSES) or (
            attrs.get("aria-hidden")=="true" or "hidden" in attrs)
        blocked=blocked or any(s[1] for s in self.stack)
        if tag in {"p","h2","h3","h4","h5","h6"} and not blocked:
            self.finish()
            self.current=[]
            self.current_tag=tag
        if tag=="br" and self.current is not None and not blocked:
            self.current.append(" ")
        if tag not in VOID:
            self.stack.append((tag,blocked))

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self,tag):
        if tag==self.current_tag:
            self.finish()
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:
                del self.stack[i:]
                break

    def handle_data(self,data):
        if self.current is not None and not any(s[1] for s in self.stack):
            self.current.append(data)

    def finish(self):
        if self.current is not None:
            value=re.sub(r"\s+"," ","".join(self.current)).strip()
            if value:
                level=0 if self.current_tag=="p" else int(self.current_tag[1])
                self.blocks.append((level,value))
                if not level:
                    self.paragraphs.append(value)
            self.current=None
            self.current_tag=None


def extract_lead(html: str, *, max_chars=12000, max_words=None):
    if not 200<=max_chars<=100000:
        raise ValueError("invalid article character limit")
    if max_words is not None and not 1<=max_words<=30000:
        raise ValueError("invalid article word limit")
    parser=LeadParser()
    parser.feed(html)
    parser.close()
    parser.finish()
    chosen=[]
    length=0
    words=0
    for p in parser.paragraphs:
        paragraph_words=len(p.split())
        if max_words is not None and words+paragraph_words>max_words:
            break
        words+=paragraph_words
        if length+len(p)+(2 if chosen else 0)>max_chars:
            break
        chosen.append(p)
        length+=len(p)+(2 if len(chosen)>1 else 0)
    if not chosen:
        raise ValueError("no complete paragraph fits extraction limit")
    return "\n\n".join(chosen)


# Bibliography/navigation headings are excluded, not played as article content.
_END_SECTIONS=frozenset({"примечания","литература","ссылки","см. также","источники",
                        "references","external links","see also","bibliography",
                        "further reading","notes","sources"})

def extract_article(html: str, *, max_chars=12000, max_words=None):
    if not 200<=max_chars<=100000 or (max_words is not None and not 1<=max_words<=30000):
        raise ValueError("invalid extraction limits")
    parser=LeadParser()
    parser.feed(html)
    parser.close()
    parser.finish()
    blocks=[]
    headings=[]
    pending=[]
    length=words=0
    for level,value in parser.blocks:
        if level:
            if value.casefold() in _END_SECTIONS:
                break
            # Retain ancestors; discard orphan headings at the same/lower level.
            pending=[(l,v) for l,v in pending if l<level]
            pending.append((level,value))
            continue
        group=pending+[(0,value)]
        extra=sum(len(v)+(2 if blocks or i else 0) for i,(_,v) in enumerate(group))
        extra_words=sum(len(v.split()) for _,v in group)
        if length+extra>max_chars or (max_words is not None and words+extra_words>max_words):
            break
        for l,v in group:
            start=length+(2 if blocks else 0)
            end=start+len(v)
            if l:
                headings.append({"start":start,"end":end,"level":l})
            blocks.append(v)
            length=end
        words+=extra_words
        pending=[]
    if not blocks:
        raise ValueError("no complete paragraph fits extraction limit")
    return "\n\n".join(blocks),tuple(headings)


def fetch_article(language: str, *, title=None, revision_id=None,
                  user_agent: str, max_chars=12000, full_article=False, max_words=None, opener=urlopen):
    if language not in {"ru","en"} or (title is None)==(revision_id is None):
        raise ValueError("choose a supported language and exactly one title or revision")
    if not isinstance(user_agent,str) or len(user_agent)<20 or not user_agent.isascii() or any(ord(c)<32 for c in user_agent):
        raise ValueError("provide a descriptive ASCII User-Agent with contact information")
    if revision_id is not None and (not isinstance(revision_id,int) or revision_id<1):
        raise ValueError("invalid Wikipedia revision")
    if title is not None and (not isinstance(title,str) or not title.strip() or len(title)>300):
        raise ValueError("invalid Wikipedia title")
    host=f"https://{language}.wikipedia.org"
    params={"action":"parse","format":"json","formatversion":2,
            "prop":"text|revid|properties","maxlag":5}
    if not full_article:
        params["section"]=0
    if title is not None:
        params.update(page=title,redirects=1)
    else:
        params["oldid"]=revision_id
    request=Request(host+"/w/api.php?"+urlencode(params),
                    headers={"User-Agent":user_agent,"Accept":"application/json"})
    with opener(request,timeout=30) as response:
        payload=response.read(MAX_RESPONSE+1)
    if len(payload)>MAX_RESPONSE:
        raise ValueError("Wikipedia response too large")
    doc=json.loads(payload)
    if "error" in doc:
        raise ValueError(f"Wikipedia API error: {doc['error'].get('code','unknown')}")
    result=doc["parse"]
    if result.get("ns",0)!=0 or not isinstance(result.get("revid"),int):
        raise ValueError("not a main-namespace Wikipedia article")
    props=result.get("properties",[])
    names=set(props) if isinstance(props,dict) else {p.get("name") for p in props}
    if "disambiguation" in names:
        raise ValueError("disambiguation pages are not playable articles")
    actual=result["revid"]
    if revision_id is not None and actual!=revision_id:
        raise ValueError("Wikipedia returned a different revision")
    html=result["text"]
    if not isinstance(html,str):
        raise ValueError("unexpected Wikipedia HTML format")
    body,headings=extract_article(html,max_chars=max_chars,max_words=max_words) if full_article else (extract_lead(html,max_chars=max_chars,max_words=max_words),())
    return Article(language,result["title"].strip(),body,
                   "wikipedia",actual,"CC-BY-SA-4.0",f"{host}/w/index.php?oldid={actual}",headings)
