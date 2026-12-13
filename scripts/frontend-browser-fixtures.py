"""Synthetic browser acceptance only; never used by the production build."""
import json
from pathlib import Path
import re
import sys

out=Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
samples={
    "ru":("Городской транспорт",
          "В крупных городах люди пользуются общественным транспортом. "
          "Он позволяет добираться до работы и учёбы, посещать музеи и театры. "
          "По городу проходят дороги, а между районами курсируют автобусы.\n\n"
          "История города.\n\n"
          "В центре города часто находится станция метро. "
          "На улицах и дорогах можно встретить трамваи и велосипеды. "
          "Для жителей важны доступность, удобство и безопасность.\n\n"
          "Развитие транспортной сети меняет облик города. "
          "Новые маршруты связывают жилые районы с общественными пространствами.",
          {"в","до","и","он","по","а","между","на","для","с"},
          {"городах":"ах","крупных":"ых","транспортом":"ом","городу":"у","города":"а",
           "районами":"ами","улицах":"ах","жителей":"ей","новые":"ые","транспортной":"ой",
           "пространствами":"ами","городской":"ой"},
          {"город":["городской","городах","городу","города"],"дорога":["дороги","дорогах"],"транспорт":["транспорт","транспортом"]}),
    "en":("Urban transport",
          "The city has a network of roads and public transport. "
          "People travel to work and school by bus or train.\n\n"
          "History\n\n"
          "Many cities have railway stations and underground lines. "
          "Walking and cycling are useful ways of travelling.\n\n"
          "New routes connect residential areas with public spaces.",
          {"the","a","of","and","to","by","or","with","are"},
          {"roads":"s","cities":"ies","stations":"s","routes":"s","spaces":"s"},
          {"city":["city","cities"]}),
}
for lang,(title,body,visible,endings,aliases) in samples.items():
    text=title+"\n\n"+body
    matches=list(re.finditer(r"\w+|[^\w\s]",text))
    tokens=[]
    index={}
    title_ids=[]
    hints=[]
    for i,m in enumerate(matches):
        word=m.group()
        key=word.lower().replace("ё","е")
        is_visible=key in visible or not word.isalnum()
        gap=text[m.end():matches[i+1].start() if i+1<len(matches) else len(text)]
        end=endings.get(key,"")
        ranges=[{"start":len(word)-len(end),"end":len(word)}] if end and not is_visible else []
        tokens.append({"id":i,"text":word,"pos":"NOUN" if not is_visible else "X",
                       "initiallyVisible":is_visible,"visibleRanges":ranges,"whitespaceAfter":gap})
        if m.start()<len(title):
            title_ids.append(i)
        elif not is_visible:
            hints.append(i)
        if not is_visible:
            index.setdefault(key,[]).append(i)
    for guess,forms in aliases.items():
        ids=set(index.get(guess,[]))
        for form in forms:
            ids.update(index.get(form,[]))
        index[guess]=sorted(ids)
    heading="История города." if lang=="ru" else "History"
    start=text.index(heading)
    heading_ids=[i for i,m in enumerate(matches) if start<=m.start()<start+len(heading)]
    sections=[{"startTokenId":heading_ids[0],"endTokenId":heading_ids[-1]+1,"level":2}]
    puzzle={"schemaVersion":1,"engineVersion":"browser-fixture","language":lang,
            "source":{"provider":"synthetic","article":title,"revisionId":1,"license":"CC0-1.0"},
            "titleTokenIds":title_ids,"sections":sections,"tokens":tokens,"answerIndex":index,"hintEligibleTokenIds":hints}
    (out/(lang+".json")).write_text(json.dumps(puzzle,ensure_ascii=False),encoding="utf-8")
