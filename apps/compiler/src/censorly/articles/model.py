from dataclasses import dataclass
import hashlib
import json
from pathlib import Path


@dataclass(frozen=True)
class Article:
    language: str
    title: str
    body: str
    provider: str
    revision_id: int
    license: str
    url: str = ""
    headings: tuple[dict, ...] = ()

    def __post_init__(self):
        if self.language not in {"ru","en"} or not isinstance(self.revision_id,int) or isinstance(self.revision_id,bool) or self.revision_id<1:
            raise ValueError("invalid language or revision")
        for value in (self.title,self.body,self.provider,self.license):
            if not isinstance(value,str) or not value.strip():
                raise ValueError("empty article field")
        if self.title != self.title.strip() or "\n" in self.title or self.body != self.body.strip():
            raise ValueError("article title/body must be trimmed, title on one line")
        if len(self.title)>300 or len(self.body)>100000:
            raise ValueError("article exceeds input size limit")
        if any(ord(c)<32 and c not in "\n\t" for c in self.title+self.body):
            raise ValueError("invalid control character")

        if not isinstance(self.headings,(list,tuple)):
            raise ValueError("invalid headings")
        previous=0
        for heading in self.headings:
            if not isinstance(heading,dict) or set(heading)!={"start","end","level"}:
                raise ValueError("invalid heading fields")
            start,end,level=(heading[k] for k in ("start","end","level"))
            if any(type(v) is not int for v in (start,end,level)) or not previous<=start<end<=len(self.body) or not 2<=level<=6:
                raise ValueError("invalid heading range")
            value=self.body[start:end]
            if value!=value.strip() or "\n" in value or (start and self.body[start-2:start]!="\n\n") or self.body[end:end+2]!="\n\n":
                raise ValueError("heading must occupy its own block")
            previous=end
        object.__setattr__(self,"headings",tuple(dict(h) for h in self.headings))

    @property
    def text_hash(self):
        return hashlib.sha256((self.title+"\n\n"+self.body).encode("utf-8")).hexdigest()

    def source(self):
        result={"provider":self.provider,"article":self.title,"revisionId":self.revision_id,"license":self.license}
        if self.url:
            result["url"]=self.url
        return result

    @classmethod
    def load(cls,path: Path):
        return cls(**json.loads(path.read_text(encoding="utf-8")))
