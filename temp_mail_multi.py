import requests
import pyperclip
import random
import string
import time
import re
import sys
import msvcrt

PROXY_URL = ""
USE_SYSTEM_PROXY = True
CHECK_IP_URL = "https://api.ipify.org?format=json"

AUTO_REFRESH_SECONDS = 5


class BaseProvider:
    def __init__(self, session):
        self.session = session
        self.address = ""
        self.password = ""

    def create_mailbox(self):
        raise NotImplementedError

    def check_messages(self):
        raise NotImplementedError

    def read_message(self, message_id):
        raise NotImplementedError

    def get_name(self):
        raise NotImplementedError


def random_name(n=10):
    chars = string.ascii_lowercase + string.digits
    return "".join(random.choice(chars) for _ in range(n))


def random_password(n=12):
    chars = string.ascii_letters + string.digits
    return "".join(random.choice(chars) for _ in range(n))


class MailTmProvider(BaseProvider):
    BASE = "https://api.mail.tm"

    def __init__(self, session):
        super().__init__(session)
        self.token = ""

    def _headers(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def get_name(self):
        return "Mail.tm"

    def create_mailbox(self):
        try:
            r = self.session.get(f"{self.BASE}/domains", timeout=15)
            if r.status_code != 200:
                return False, f"domains 请求失败: HTTP {r.status_code}"
            data = r.json()
            items = data.get("hydra:member", [])
            if not items:
                return False, "没有可用域名"
            domain = items[0].get("domain")
            if not domain:
                return False, "域名字段缺失"

            self.address = f"{random_name()}@{domain}"
            self.password = random_password()

            r = self.session.post(f"{self.BASE}/accounts", json={"address": self.address, "password": self.password}, timeout=15)
            if r.status_code not in (200, 201):
                return False, f"创建邮箱失败: HTTP {r.status_code} {r.text[:120]}"

            r = self.session.post(f"{self.BASE}/token", json={"address": self.address, "password": self.password}, timeout=15)
            if r.status_code != 200:
                return False, f"获取 token 失败: HTTP {r.status_code} {r.text[:120]}"
            token_data = r.json()
            self.token = token_data.get("token", "")
            if not self.token:
                return False, "token 字段为空"
            return True, "ok"
        except requests.RequestException as e:
            return False, f"网络错误: {e}"
        except ValueError as e:
            return False, f"JSON 解析失败: {e}"

    def check_messages(self):
        try:
            r = self.session.get(f"{self.BASE}/messages", headers=self._headers(), timeout=15)
            if r.status_code != 200:
                return False, f"读取邮件列表失败: HTTP {r.status_code}", []
            data = r.json()
            items = data.get("hydra:member", [])
            result = []
            for m in items:
                result.append({
                    "id": m.get("id", ""),
                    "from": (m.get("from") or {}).get("address", "未知"),
                    "subject": m.get("subject", ""),
                    "intro": m.get("intro", ""),
                })
            return True, "ok", result
        except requests.RequestException as e:
            return False, f"网络错误: {e}", []
        except ValueError as e:
            return False, f"JSON 解析失败: {e}", []

    def read_message(self, message_id):
        try:
            r = self.session.get(f"{self.BASE}/messages/{message_id}", headers=self._headers(), timeout=15)
            if r.status_code != 200:
                return False, f"读取邮件详情失败: HTTP {r.status_code}", ""
            data = r.json()
            body = data.get("text") or data.get("html") or ""
            if isinstance(body, list):
                body = "\n".join(body)
            return True, "ok", str(body)
        except requests.RequestException as e:
            return False, f"网络错误: {e}", ""
        except ValueError as e:
            return False, f"JSON 解析失败: {e}", ""


class MailGwProvider(MailTmProvider):
    BASE = "https://api.mail.gw"

    def get_name(self):
        return "Mail.gw"


class GuerrillaProvider(BaseProvider):
    BASE = "http://api.guerrillamail.com/ajax.php"

    def __init__(self, session):
        super().__init__(session)
        self.sid_token = ""
        self.email_user = ""

    def get_name(self):
        return "Guerrilla Mail"

    def create_mailbox(self):
        try:
            self.email_user = random_name(10)
            r = self.session.get(self.BASE, params={"f": "set_email_user", "email_user": self.email_user}, timeout=15)
            if r.status_code != 200:
                return False, f"设置邮箱失败: HTTP {r.status_code}"
            data = r.json()
            self.address = data.get("email_addr", "")
            self.sid_token = data.get("sid_token", "")
            self.password = ""
            if not self.address:
                return False, "返回邮箱地址为空"
            return True, "ok"
        except requests.RequestException as e:
            return False, f"网络错误: {e}"
        except ValueError as e:
            return False, f"JSON 解析失败: {e}"

    def check_messages(self):
        try:
            r = self.session.get(self.BASE, params={"f": "get_email_list", "offset": 0, "sid_token": self.sid_token}, timeout=15)
            if r.status_code != 200:
                return False, f"读取邮件列表失败: HTTP {r.status_code}", []
            data = r.json()
            items = data.get("list", []) or []
            result = []
            for m in items:
                result.append({
                    "id": m.get("mail_id", ""),
                    "from": m.get("mail_from", "未知"),
                    "subject": m.get("mail_subject", ""),
                    "intro": m.get("mail_excerpt", ""),
                })
            return True, "ok", result
        except requests.RequestException as e:
            return False, f"网络错误: {e}", []
        except ValueError as e:
            return False, f"JSON 解析失败: {e}", []

    def read_message(self, message_id):
        try:
            r = self.session.get(self.BASE, params={"f": "fetch_email", "email_id": message_id, "sid_token": self.sid_token}, timeout=15)
            if r.status_code != 200:
                return False, f"读取邮件详情失败: HTTP {r.status_code}", ""
            data = r.json()
            body = data.get("mail_body") or data.get("mail_excerpt") or ""
            return True, "ok", str(body)
        except requests.RequestException as e:
            return False, f"网络错误: {e}", ""
        except ValueError as e:
            return False, f"JSON 解析失败: {e}", ""


def make_session():
    s = requests.Session()
    s.trust_env = True if USE_SYSTEM_PROXY else False
    if PROXY_URL.strip():
        s.proxies.update({"http": PROXY_URL.strip(), "https": PROXY_URL.strip()})
    return s


def check_exit_ip(session):
    try:
        r = session.get(CHECK_IP_URL, timeout=15)
        if r.status_code == 200:
            data = r.json()
            return data.get("ip", "未知")
        return f"检测失败(HTTP {r.status_code})"
    except Exception as e:
        return f"检测失败({e})"


def extract_code(subject, body):
    text_sub = subject or ""
    text_body = body or ""

    codes = re.findall(r"\b[A-Z0-9]{6}\b", text_sub)
    for c in codes:
        return c

    codes = re.findall(r"\b[A-Z0-9]{6}\b", text_body)
    for c in codes:
        return c

    nums = re.findall(r"\b\d{4,8}\b", text_sub + "\n" + text_body)
    for n in nums:
        if re.match(r"^(19\d\d|20\d\d)$", n):
            continue
        return n
    return ""


def choose_provider(session, mode):
    providers = {
        "2": MailTmProvider(session),
        "3": MailGwProvider(session),
        "4": GuerrillaProvider(session),
    }
    if mode in providers:
        p = providers[mode]
        ok, msg = p.create_mailbox()
        return (p if ok else None), (msg if ok else f"{p.get_name()} 初始化失败: {msg}")

    errors = []
    for p in [MailTmProvider(session), MailGwProvider(session), GuerrillaProvider(session)]:
        ok, msg = p.create_mailbox()
        if ok:
            return p, "ok"
        errors.append(f"{p.get_name()}: {msg}")
    return None, " | ".join(errors)


def copy_text(label, value):
    if not value:
        print(f"{label}为空，无法复制")
        return
    try:
        pyperclip.copy(value)
        print(f"已复制{label}: {value}")
    except Exception:
        print("复制失败，可能未安装 pyperclip。请执行: pip install pyperclip")


def print_menu():
    print("请选择模式：")
    print("1 = 自动选择可用接口")
    print("2 = Mail.tm")
    print("3 = Mail.gw")
    print("4 = Guerrilla Mail")
    print("q = 退出")


def print_status(ip, provider, latest_code):
    manual_proxy = "是" if PROXY_URL.strip() else "否"
    print("-" * 70)
    print(f"当前 Python 出口 IP：{ip}")
    print(f"当前是否使用手动代理：{manual_proxy}")
    print(f"当前接口：{provider.get_name()}")
    print(f"当前邮箱：{provider.address}")
    print(f"当前密码：{provider.password if provider.password else '无'}")
    print(f"latest_code：{latest_code if latest_code else '无'}")
    print("快捷键：c=复制当前邮箱 v=复制最新验证码 r=手动刷新邮件 n=换一个新邮箱 s=切换接口 q=退出")
    print("输入邮件序号(如 1/2/3) = 查看邮件完整正文")


def main():
    print("工具用途声明：仅用于个人合法测试收验证码，防止主邮箱收到广告邮件。")
    print("不做发件、不做批量注册、不自动提交验证码、不自动注册任何网站。\n")

    session = make_session()

    while True:
        print_menu()
        mode = input("请输入模式: ").strip().lower()
        if mode == "q":
            print("退出。")
            return
        if mode not in ("1", "2", "3", "4"):
            print("无效输入。\n")
            continue

        provider, msg = choose_provider(session, mode)
        if not provider:
            print(f"接口初始化失败：{msg}\n")
            continue

        seen_ids = set()
        messages_cache = []
        latest_code = ""
        ip = check_exit_ip(session)
        print_status(ip, provider, latest_code)
        last_refresh = 0

        while True:
            now = time.time()
            if now - last_refresh >= AUTO_REFRESH_SECONDS:
                ok, m, msgs = provider.check_messages()
                last_refresh = now
                if not ok:
                    print(f"刷新失败：{m}")
                else:
                    messages_cache = msgs
                    if not msgs:
                        print("邮件列表为空")
                    for i, mail in enumerate(msgs, start=1):
                        mid = str(mail.get("id", ""))
                        is_new = mid and mid not in seen_ids
                        if mid:
                            seen_ids.add(mid)
                        code = extract_code(mail.get("subject", ""), mail.get("intro", ""))
                        if code:
                            latest_code = code
                        if is_new:
                            print("\n收到新邮件！")
                            print(f"[{i}] 发件人: {mail.get('from','')} | 标题: {mail.get('subject','')} | 预览: {mail.get('intro','')} | 验证码: {code if code else '未识别'}")

            if msvcrt.kbhit():
                ch = msvcrt.getwch().strip().lower()
                if not ch:
                    continue
                if ch == "c":
                    copy_text("邮箱", provider.address)
                elif ch == "v":
                    if latest_code:
                        copy_text("验证码", latest_code)
                    else:
                        print("当前还没有识别到验证码")
                elif ch == "r":
                    last_refresh = 0
                    print("手动刷新中...")
                elif ch == "n":
                    ip = check_exit_ip(session)
                    ok, create_msg = provider.create_mailbox()
                    if ok:
                        seen_ids = set()
                        messages_cache = []
                        latest_code = ""
                        print_status(ip, provider, latest_code)
                    else:
                        print(f"换新邮箱失败：{create_msg}")
                elif ch == "s":
                    print("\n切换接口。")
                    break
                elif ch == "q":
                    print("退出。")
                    return
                elif ch.isdigit():
                    idx = int(ch) - 1
                    if 0 <= idx < len(messages_cache):
                        mid = messages_cache[idx].get("id", "")
                        ok, dmsg, body = provider.read_message(mid)
                        if ok:
                            code = extract_code(messages_cache[idx].get("subject", ""), body)
                            if code:
                                latest_code = code
                            print("\n----- 邮件正文开始 -----")
                            print(body)
                            print("----- 邮件正文结束 -----")
                            print(f"识别验证码: {code if code else '未识别'}")
                        else:
                            print(f"读取失败：{dmsg}")
                    else:
                        print("无效序号")
            time.sleep(0.2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已退出")

    print("\n使用方式：")
    print("pip install requests pyperclip")
    print("python temp_mail_multi.py")
