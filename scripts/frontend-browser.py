"""Real Chromium browser acceptance against Go + PostgreSQL."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright,expect

base=sys.argv[1]
output=Path(sys.argv[2])
output.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    desktop=browser.new_context(viewport={"width":1440,"height":900},color_scheme="light")
    page=desktop.new_page()
    errors=[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    # Old language preferences must not select the legacy English catalog.
    page.add_init_script("localStorage.setItem('censorly.language', 'en')")
    page.goto(base)
    field=page.get_by_role("textbox",name="Ваше слово")
    expect(field).to_be_visible(timeout=20000)
    expect(page.locator(".article")).to_have_attribute("lang","ru")
    expect(page.get_by_role("button",name="English",exact=True)).to_have_count(0)
    expect(page.get_by_test_id("article-title")).not_to_contain_text("Городской транспорт")
    assert page.locator(".redaction").count()>10
    heading=page.locator("h2.article-section")
    expect(heading).to_have_count(1)
    expect(heading.locator(".redaction")).to_have_count(2)
    assert heading.evaluate("(e)=>parseFloat(getComputedStyle(e).fontSize)") > page.locator(".article-prose").first.evaluate("(e)=>parseFloat(getComputedStyle(e).fontSize)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=str(output/"desktop-light.png"),full_page=True)

    # Real action; the server commits, but the client loses the response.
    def lose_response(route):
        route.fetch()
        route.abort()
    page.route("**/guesses*",lose_response,times=1)
    field.fill("дорога")
    field.press("Enter")
    retry=page.get_by_role("button",name="Повторить отправку",exact=True)
    expect(retry).to_be_visible()
    retry.click()
    expect(page.get_by_role("status")).to_contain_text("Открыто слов:")
    expect(page.locator(".history-list")).to_contain_text("дорога")
    expect(page.locator(".history-heading .count")).to_have_text("1")
    # Hold the first request while another is accepted into the FIFO.
    # Both must survive an interrupted network request and full reload.
    held=[]
    page.route("**/guesses*",lambda route:held.append(route),times=1)
    with page.expect_request(lambda r:r.method=="POST" and "/guesses" in r.url):
        field.fill("несуществующийответ")
        field.press("Enter")
    field.fill("ещёнеизвестноеслово")
    field.press("Enter")
    expect(page.get_by_role("status")).to_contain_text("В очереди: 2")
    expect(page.get_by_role("button",name="Подсказка, осталось 3")).to_be_disabled()
    # Poll the committed journal, not just optimistic UI state.
    read_queue="""async()=>{
      const db=await new Promise((resolve,reject)=>{
        const req=indexedDB.open('censorly-public-v1',1);
        req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);
      });
      const records=await new Promise((resolve,reject)=>{
        const req=db.transaction('sessions').objectStore('sessions').getAll();
        req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);
      });
      db.close();
      return records.find(r=>r.pending&&r.queue?.length===2)||null;
    }"""
    saved=page.wait_for_function(read_queue).json_value()
    assert len(held)==1
    held[0].abort()
    expect(retry).to_be_visible()
    assert saved["queue"][0]["guess"]=="несуществующийответ"
    assert saved["queue"][1]["guess"]=="ещёнеизвестноеслово"
    assert saved["queue"][0]==saved["pending"]
    persisted=page.evaluate("""async()=>{
      const db=await new Promise((resolve,reject)=>{
        const req=indexedDB.open('censorly-public-v1',1);
        req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);
      });
      const records=await new Promise((resolve,reject)=>{
        const req=db.transaction('sessions').objectStore('sessions').getAll();
        req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);
      });
      db.close();
      return records.find(r=>r.pending);
    }""")
    assert persisted["pending"]["requestId"]==saved["pending"]["requestId"]
    assert "answerIndex" not in saved["view"]
    assert "source" not in saved["view"] or saved["view"]["source"] is None
    page.reload()
    expect(retry).to_be_visible()
    sent=[]
    def record_request(request):
        if request.method=="POST" and "/guesses" in request.url:
            sent.append(request.post_data_json["requestId"])
    page.on("request",record_request)
    retry.click()
    expect(page.locator(".history-heading .count")).to_have_text("3")
    expect(page.get_by_role("button",name="Подсказка, осталось 3")).to_be_enabled()
    page.remove_listener("request",record_request)
    assert sent==[a["requestId"] for a in saved["queue"]],sent
    expect(retry).not_to_be_visible()
    page.get_by_role("button",name="Совпадения",exact=True).click()
    expect(page.locator(".history-list")).to_contain_text("дорога")
    page.locator(".history-row").filter(has_text="дорога").click()
    expect(page.locator(".word-highlight")).to_have_count(2)
    expect(page.locator(".word-current")).to_have_count(1)
    first_id=page.locator(".word-current").get_attribute("data-token-id")
    nav=page.get_by_role("navigation",name="Вхождения слова")
    expect(nav.locator(".occurrence-count")).to_have_text("1/2")
    expect(nav.get_by_role("button",name="Предыдущее вхождение")).to_be_disabled()
    nav.get_by_role("button",name="Следующее вхождение").click()
    expect(nav.locator(".occurrence-count")).to_have_text("2/2")
    expect(nav.get_by_role("button",name="Следующее вхождение")).to_be_disabled()
    assert int(page.locator(".word-current").get_attribute("data-token-id"))>int(first_id)
    nav.get_by_role("button",name="Предыдущее вхождение").click()
    expect(page.locator(".word-current")).to_have_attribute("data-token-id",first_id)
    page.get_by_role("button",name="Подсказка, осталось 3").click()
    expect(page.get_by_test_id("article-title").locator(".word-lock")).to_have_count(2)
    expect(page.get_by_test_id("article-title").locator(".hint-target")).to_have_count(0)
    target=page.locator(".hint-target").last
    target_id=target.get_attribute("data-token-id")
    target.click()
    expect(page.get_by_role("button",name="Подсказка, осталось 2")).to_be_visible()
    assert "word-hidden" not in page.locator(f"[data-token-id='{target_id}']").get_attribute("class")
    page.reload()
    expect(page.locator(".history-heading .count")).to_have_text("3")
    expect(page.get_by_role("button",name="Подсказка, осталось 2")).to_be_visible()
    page.get_by_role("button",name="Настройки",exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.get_by_role("button",name="Тёмное",exact=True).click()
    expect(page.locator("html")).to_have_attribute("data-theme","dark")
    page.get_by_role("button",name="С учётом видимого окончания",exact=True).click()
    word=page.get_by_test_id("article-title").locator("[data-token-id='0'] .word-length")
    total=word.inner_text()
    page.get_by_role("button",name="Только скрытые буквы",exact=True).click()
    hidden=word.inner_text()
    assert 0 < int(hidden) < int(total)
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.reload()
    expect(word).to_have_text(hidden)
    page.screenshot(path=str(output/"desktop-dark.png"),full_page=True)
    field.fill("город")
    field.press("Enter")
    expect(page.locator(".history-heading .count")).to_have_text("4")
    field.fill("транспорт")
    field.press("Enter")
    expect(page.get_by_role("heading",name="Статья разгадана")).to_be_visible()
    expect(page.get_by_test_id("article-title")).to_contain_text("Городской транспорт")
    expect(heading).to_contain_text("История города.")
    page.get_by_role("button",name="Статистика",exact=True).click()
    expect(page.get_by_role("dialog")).to_contain_text("Побед")
    expect(page.locator(".stat-cell").filter(has_text="Побед")).to_contain_text("1")
    page.keyboard.press("Escape")
    page.get_by_role("button",name="Задания",exact=True).click()
    archive=page.get_by_role("dialog",name="Задания")
    expect(archive.locator(".catalog-row").first).to_contain_text("Решено")
    expect(archive.locator(".archive-list .list-row")).to_have_count(2)
    expect(archive.get_by_role("button",name="English",exact=True)).to_have_count(0)
    expect(archive.get_by_role("button",name="Русский",exact=True)).to_have_count(0)
    page.get_by_role("dialog").locator(".archive-list .list-row").last.click()
    expect(field).to_be_visible()
    expect(page.locator(".history-heading .count")).to_have_text("0")
    expect(page.locator(".article")).to_have_attribute("lang","ru")
    assert not errors,errors

    mobile=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,color_scheme="light",device_scale_factor=1)
    phone=mobile.new_page()
    phone.on("pageerror",lambda e: errors.append(str(e)))
    phone.goto(base)
    expect(phone.get_by_role("textbox",name="Ваше слово")).to_be_visible()
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(phone.locator("h2.article-section")).to_have_count(1)
    phone.screenshot(path=str(output/"mobile-light.png"),full_page=True)
    phone.get_by_role("button",name="Открыть меню").click()
    expect(phone.get_by_role("dialog",name="Обзор")).to_be_visible()
    expect(phone.get_by_role("dialog").get_by_text("Язык статьи",exact=True)).to_have_count(0)
    phone.screenshot(path=str(output/"mobile-menu.png"))
    phone.get_by_role("dialog").get_by_role("button",name="Закрыть").click()
    phone.get_by_role("textbox",name="Ваше слово").fill("дорога")
    phone.get_by_role("button",name="Отправить слово").click()
    expect(phone.get_by_role("status")).to_contain_text("Открыто слов:")
    expect(phone.get_by_role("textbox",name="Ваше слово")).to_be_focused()
    phone.get_by_role("textbox",name="Ваше слово").fill("слово")
    phone.get_by_role("textbox",name="Ваше слово").press("Enter")
    expect(phone.get_by_role("status")).to_contain_text("Нет совпадений")
    expect(phone.get_by_role("textbox",name="Ваше слово")).to_be_focused()
    phone.get_by_role("button",name="История ответов").click()
    expect(phone.get_by_role("dialog",name="История ответов")).to_contain_text("дорога")
    phone.screenshot(path=str(output/"mobile-history.png"))
    phone.get_by_role("dialog").locator(".history-row").filter(has_text="дорога").click()
    expect(phone.get_by_role("dialog")).to_have_count(0)
    expect(phone.locator(".word-highlight")).to_have_count(2)
    expect(phone.locator(".occurrence-count")).to_have_text("1/2")
    phone.get_by_role("button",name="Следующее вхождение").click()
    expect(phone.locator(".occurrence-count")).to_have_text("2/2")
    expect(phone.locator(".word-current")).to_have_count(1)
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    phone.screenshot(path=str(output/"mobile-occurrences.png"))
    assert not errors,errors
    browser.close()
print("Desktop and mobile browser acceptance passed")
