"""Exercise the Chat UI with a mock IPC fixture or verify pointer docking on native WebView2."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright


MOCK = """
({study}) => {
  const data = JSON.parse(sessionStorage.getItem('chat-test-clarification')) ??
    { messages: [], events: [], run: null, count: 0 };
  const defaultUser = { id: 'operator', username: 'operator', admin: false };
  let user = defaultUser, timers = [];
  function event(kind, fields) {
    data.events.push({ seq: data.events.length + 1, runId: data.run.id, kind, data: fields });
  }
  function submit(text, model, effort, attachments) {
    data.run = { id: 'run-' + ++data.count, status: 'queued', author: user.username, model, effort };
    data.messages.push({ seq: data.messages.length + 1, role: 'user', text, author: user.username, runId: data.run.id,
      attachments: attachments?.map(({ name, mime }) => ({ name, mime, size: 1, sha256: '0'.repeat(64) })) });
    event('queued', data.run);
    if (text === 'Hãy chờ') return data.run;
    if (text === 'Thiết kế BESS') {
      data.run.status = 'awaiting_input';
      event('clarification', {
        id: 'architecture', field: 'architecture', inputType: 'text', question: 'BESS sẽ đặt ở đâu?',
        options: [{ id: 'cabinet', label: 'Tủ BESS' }, { id: 'container', label: 'Container BESS' },
          { id: 'station', label: 'BESS trong nhà trạm' }],
      });
      event('stage', { stage: 'research', taskId: 'search', status: 'running', label: 'Đang tra tài liệu' });
      sessionStorage.setItem('chat-test-clarification', JSON.stringify(data));
      return data.run;
    }
    const later = (callback, ms) => timers.push(setTimeout(callback, ms));
    later(() => {
      data.run.status = 'running';
      event('stage', { stage: 'check', label: 'Đang kiểm tra thiết kế' });
      event('delta', { text: 'Đang đối chiếu dữ liệu…' });
    }, 100);
    later(() => {
      event('reset', {});
      event('delta', { text: 'Đã kiểm tra.' });
      event('artifact', { type: 'revision', id: 'r0', revisionId: 'r0', label: 'Mở kết quả kiểm tra r0' });
      event('completed', { text: 'Đã kiểm tra.' });
      data.messages.push({ seq: data.messages.length + 1, role: 'assistant', text: 'Đã kiểm tra.',
        author: 'Studio', runId: data.run.id, model, effort });
      data.run = null;
    }, 1100);
    return data.run;
  }
  const connection = () => ({ serverUrl: 'https://localhost:8443', user, projectId: user ? '40hc' : null });
  Object.defineProperty(window, '__TAURI_INTERNALS__', { value: {
    async invoke(command, { method, params }) {
      if (command !== 'bess_request') throw Error('Unexpected command: ' + command);
      switch (method) {
        case 'studio_connection': return connection();
        case 'studio_projects': return [{ id: '40hc', title: 'Mẫu 40HC', role: 'operator' }];
        case 'studio_project_version': return { revisionId: study.revisionId, cadVersion: 0, contextVersion: null };
        case 'studio_sign_out': user = null; return connection();
        case 'studio_connect': user = defaultUser; return connection();
        case 'get_study': return study;
        case 'get_revision': return study;
        case 'get_standards': return [];
        case 'get_cad': return { revisionId: study.revisionId, cadVersion: 0, assets: [], meshes: [], issues: [] };
        case 'get_engineering': return { revisionId: study.revisionId, cadVersion: 0, installation: [], maintenance: [], issues: [] };
        case 'get_chatgpt': return { state: 'connected', planUsageEnabled: true,
          accounts: [{ id: 'oauth-test', name: 'Mock account', active: true, planUsageEnabled: true, connected: true }], message: null };
        case 'list_chatgpt_models': return [{ slug: 'gpt-6.1-sol', displayName: 'GPT-6.1 Sol' }, { slug: 'gpt-6-sol', displayName: 'GPT-6 Sol' }];
        case 'studio_chat': return { messages: structuredClone(data.messages), activeRun: structuredClone(data.run),
          latestSeq: data.events.length, nextBeforeSeq: null,
          activeEvents: data.run ? structuredClone(data.events.filter(({runId}) => runId === data.run.id)) : [] };
        case 'studio_events': return structuredClone(data.events.filter(({ seq }) => seq > params.afterSeq));
        case 'studio_send':
          if (params.model !== 'gpt-6.1-sol' || params.effort !== (params.text === 'Kiểm tra tuyến cáp' ? 'medium' : 'xhigh')) {
            throw Error('Expected effort selected for this run');
          }
          if (!params.text && params.attachments?.[0]?.dataBase64 !== 'Zw==') throw Error('Expected pasted attachment');
          return submit(params.text, params.model, params.effort, params.attachments);
        case 'studio_stop': {
          if (params.runId !== data.run.id) throw Error('Invalid stop target');
          timers.forEach(clearTimeout);
          event('cancelled', {});
          const stopped = { ...data.run, status: 'cancelled' };
          data.run = null;
          sessionStorage.removeItem('chat-test-clarification');
          return stopped;
        }
        case 'studio_answer_clarification': {
          if (params.runId !== data.run.id || params.projectId !== '40hc' || params.questionId !== 'architecture'
              || params.value !== 'Trong nhà trạm') throw Error('Invalid clarification answer');
          data.run.status = 'running';
          event('clarification_answered', { id: params.questionId });
          event('stage', { stage: 'research', taskId: 'search', status: 'completed', label: 'Đã tra tài liệu' });
          sessionStorage.removeItem('chat-test-clarification');
          return data.run;
        }
        default: throw Error('Unsupported mock method: ' + method);
      }
    },
  }});
}
"""


def docking(page: Page) -> None:
    chat = page.get_by_role("tab", name="Chat", exact=True)
    model = page.get_by_role("tab", name="Mô hình 3D", exact=True)
    expect(chat).to_be_visible(timeout=20_000)
    expect(model).to_be_visible()
    assert not page.get_by_role("tab", name="Thuộc tính", exact=True).is_visible()
    chat_box = chat.bounding_box()
    model_box = model.bounding_box()
    assert chat_box is not None and model_box is not None
    assert chat_box["x"] > model_box["x"]
    page.mouse.move(chat_box["x"] + 12, chat_box["y"] + chat_box["height"] / 2)
    page.mouse.down()
    page.mouse.move(model_box["x"] + model_box["width"] - 8, model_box["y"] + model_box["height"] / 2, steps=24)
    page.mouse.up()
    expect(page.locator(".dv-tabs-container").filter(has=model).get_by_role("tab", name="Chat")).to_be_visible()
    page.reload()
    expect(page.locator(".dv-tabs-container").filter(has=model).get_by_role("tab", name="Chat")).to_be_visible()
    layout = page.get_by_role("button", name="Cài đặt bố cục", exact=True)
    layout.click()
    page.get_by_role("button", name="Đặt lại bố cục", exact=True).click()
    page.keyboard.press("Escape")
    expect(chat).to_be_visible()
    new_box = chat.bounding_box()
    model_box = model.bounding_box()
    assert new_box is not None and model_box is not None
    assert new_box["x"] > model_box["x"]


def chat_flow(page: Page) -> None:
    chat = page.get_by_role("region", name="Chat", exact=True)
    input_ = chat.get_by_role("textbox", name="Tin nhắn cho agent")
    expect(chat.get_by_role("combobox", name="Mô hình ChatGPT")).to_have_value("gpt-6.1-sol")
    effort = chat.get_by_role("combobox", name="Mức suy luận")
    expect(effort).to_have_value("xhigh")
    effort.select_option("medium")
    input_.fill("Kiểm tra tuyến cáp")
    input_.evaluate("""input => {
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, isComposing: true }));
    }""")
    expect(input_).to_have_value("Kiểm tra tuyến cáp")
    expect(chat.get_by_role("button", name="Dừng lượt chạy")).to_have_count(0)
    input_.press("Enter")
    expect(chat.get_by_role("article", name="Agent đang xử lý").get_by_text("Medium", exact=True)).to_be_visible()
    effort.select_option("xhigh")
    expect(chat.get_by_text("Đang đối chiếu dữ liệu…", exact=True)).to_be_visible()
    expect(chat.get_by_text("Đã kiểm tra.", exact=True)).to_be_visible()
    expect(chat.get_by_role("article", name="Studio").get_by_text("Medium", exact=True)).to_be_visible()
    chat.get_by_role("button", name="Mở kết quả kiểm tra r0").click()
    expect(page.get_by_role("region", name="Kết quả kiểm tra revision đã lưu")).to_contain_text("r0")
    input_.fill("Hãy chờ")
    input_.press("Enter")
    expect(chat.get_by_role("article", name="Agent đang xử lý").get_by_text("XHigh", exact=True)).to_be_visible()
    chat.get_by_role("button", name="Dừng lượt chạy").click()
    expect(chat.get_by_text("Đã dừng lượt chạy.", exact=True)).to_be_visible()
    expect(chat.get_by_role("button", name="Thử lại lượt chạy")).to_be_enabled()
    input_.fill("Bản nháp")
    page.get_by_role("button", name="Thanh bên phải", exact=True).click()
    page.get_by_role("navigation").get_by_role("button", name="Chat", exact=True).click()
    expect(input_).to_have_value("Bản nháp")
    expect(chat.get_by_text("Đã kiểm tra.", exact=True)).to_be_visible()
    input_.fill("")
    input_.evaluate("""input => {
      const data = new DataTransfer();
      data.items.add(new File(['g'], 'mau.png', { type: 'image/png' }));
      input.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }));
    }""")
    expect(chat.get_by_role("list", name="Tệp đính kèm").get_by_text("mau.png")).to_be_visible()
    input_.press("Enter")
    expect(chat.get_by_role("list", name="Tệp đã gửi").get_by_text("mau.png")).to_be_visible()
    expect(chat.get_by_role("list", name="Tệp đính kèm")).to_have_count(0)


def clarification_flow(page: Page) -> None:
    chat = page.get_by_role("region", name="Chat", exact=True)
    input_ = chat.get_by_role("textbox", name="Tin nhắn cho agent")
    expect(chat.get_by_role("button", name="Dừng lượt chạy")).to_have_count(0)
    input_.fill("Thiết kế BESS")
    input_.press("Enter")
    dialog = page.get_by_role("dialog", name="BESS sẽ đặt ở đâu?")
    expect(dialog.get_by_role("button", name="BESS trong nhà trạm")).to_be_visible()
    page.reload()
    expect(dialog.get_by_role("button", name="Container BESS")).to_be_visible()
    dialog.get_by_role("button", name="Để sau").click()
    expect(dialog).to_have_count(0)
    chat.get_by_role("button", name="Trả lời câu hỏi").click()
    dialog.get_by_role("textbox", name="Nhập khác").fill("Trong nhà trạm")
    dialog.get_by_role("button", name="Gửi câu trả lời").click()
    expect(dialog).to_have_count(0)
    expect(chat.get_by_role("button", name="Trả lời câu hỏi")).to_have_count(0)
    expect(chat.get_by_role("article", name="Agent đang xử lý").locator(".chat-stages summary")).to_have_text("Đã tra tài liệu")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-port", type=int)
    parser.add_argument("--mock-url", default="http://127.0.0.1:1421")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        if args.native_port:
            browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{args.native_port}")
            (page,) = browser.contexts[0].pages
            docking(page)
            print("WebView2 mouse docking and restore: passed")
        else:
            browser = playwright.chromium.launch(channel="msedge")
            page = browser.new_page(viewport={"width": 1400, "height": 880})
            fixture = Path(__file__).resolve().parents[3] / "fixtures" / "40hc.json"
            study = json.loads(fixture.read_text(encoding="utf-8"))
            study.update(revisionId="r0", revisionNumber=0, issues=[])
            page.add_init_script(f"({MOCK})({json.dumps({'study': study})})")
            page.goto(args.mock_url)
            docking(page)
            chat_flow(page)
            clarification_flow(page)
            print("Mock Chat flow and mouse docking: passed")
        if args.screenshot:
            page.screenshot(path=args.screenshot, animations="disabled")
