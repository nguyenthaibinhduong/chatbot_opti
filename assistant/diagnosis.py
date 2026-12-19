"""Guided troubleshooting using customer observations and curated Help Center articles."""

import re
import unicodedata

STATUS = "360016484473"
PAIR = "360016374813"
CONTENT = "360016375153"
SCHEDULE = "360016981853"
DEFAULT = "360040943374"
PREVIEW = "360035739414"
NETWORK = "360047275934"
PLAYER = "40736654972563"
STICK = "40147900639891"

NO_NETWORK = (
    "khong co mang|mat mang|mat internet|no internet|no network|"
    "(?:khong (?:the )?ket noi(?: duoc)?|mat|cannot connect to|can t connect to) (?:mang|wi ?fi)"
)
_LABEL_STOP = {
    "cua toi", "bi", "dang", "is", "is not", "not", "khong", "online", "offline", "still", "van",
}
_VERIFY_OPTS = ("Đã khắc phục|Vẫn gặp lỗi", "Fixed|Still not working")
_STATUS_OPTS = ("Online|Offline|Chưa rõ", "Online|Offline|Not sure")

# Declarative step specs: key -> (stage, vi_text, en_text, opts_vi, opts_en, sources)
_STEPS = {
    "handoff": (
        "handoff",
        "Mình chưa xác định được nguyên nhân từ thông tin hiện có. Bạn có thể kiểm tra bản tóm tắt dưới đây và bổ sung ảnh màn hình cùng thời điểm xảy ra lỗi trước khi gửi hỗ trợ.",
        "The cause is still unclear. Review the summary below and add a screenshot and the time of the issue before contacting support.",
        "", "", (),
    ),
    "resolved": (
        "resolved",
        "Tốt rồi. Bạn có thể mở lại hội thoại này nếu sự cố tái diễn.",
        "Glad it works again. You can reopen this conversation if the issue returns.",
        "", "", (),
    ),
    "symptom": (
        "symptom",
        "Thiết bị đang gặp hiện tượng nào?",
        "What symptom do you see?",
        "Màn hình đen|Offline|Không ghép nối được", "Black screen|Offline|Cannot pair", (STATUS, PAIR),
    ),
    "pair_ask": (
        "pair",
        "Trong **Add Screen**, mã bị từ chối hay nút thêm màn hình bị mờ? Không cần gửi mã thiết bị.",
        "Is the code rejected or is **Add Screen** disabled? Keep your code private.",
        "Mã bị từ chối|Nút Add Screen bị mờ", "Code rejected|Add Screen disabled", (PAIR,),
    ),
    "pair_disabled": (
        "verify",
        "Di chuột lên **Add Screen** để xem lý do. Kiểm tra giới hạn số màn hình và nhờ quản trị viên xác nhận quyền thêm thiết bị, rồi thử mở lại Add Screen.",
        "Hover over **Add Screen** to see why it is disabled. Check the screen limit and ask an administrator to verify your permissions, then try again.",
        *_VERIFY_OPTS, (PAIR,),
    ),
    "pair_rejected": (
        "verify",
        "Nhập lại mã đúng chữ hoa và chữ thường trên thiết bị. Nếu mã có chữ thường, chọn **Use lowercase pairing code**. Sau khi ghép, kiểm tra màn hình đã xuất hiện trong **Screens**. Bạn không cần gửi mã ở đây.",
        "Match the code exactly, including case. For lowercase letters, select **Use lowercase pairing code**. Verify that the screen appears in **Screens**. Keep the code private.",
        *_VERIFY_OPTS, (PAIR,),
    ),
    "no_signal": (
        "verify",
        "Nếu TV báo **No Signal** và bạn dùng trình phát rời, kiểm tra đèn nguồn trên trình phát và chọn đúng cổng **HDMI** trên TV. Thử một cổng HDMI khác rồi kiểm tra lại hình ảnh.",
        "If the TV shows **No Signal** with an external player, check the player’s power light and select the matching **HDMI** input. Try a different HDMI port and check the picture again.",
        *_VERIFY_OPTS, (PLAYER, STICK),
    ),
    "status_unsure": (
        "status",
        "Mở cổng OptiSigns → **Screens**, tìm {name} theo tên hoặc vị trí. Nếu không có quyền, nhờ quản trị viên kiểm tra giúp. Trạng thái bên cạnh tên màn hình là gì?",
        "Open the OptiSigns portal → **Screens** and find {name} by name or location. If you lack access, ask an administrator. What status appears next to it?",
        *_STATUS_OPTS, (STATUS,),
    ),
    "status_ask": (
        "status",
        "{timing}Mình không xem được trạng thái trực tiếp. Trong **Screens**, tìm {name} và xem cột trạng thái. Thiết bị đang **Online** hay **Offline**?",
        "{timing}I can’t see the live status. Find {name} under **Screens**. Does its status show **Online** or **Offline**?",
        *_STATUS_OPTS, (STATUS,),
    ),
    "reconnect": (
        "verify",
        "Kiểm tra Wi-Fi trên trình phát và thử một mạng khác được phép sử dụng. Nếu kết nối được, nhờ IT kiểm tra mạng ban đầu. Mở lại **OptiSigns** rồi kiểm tra trạng thái **Online** trong Screens.",
        "Check Wi-Fi on the player and try another approved network. If that works, ask IT to check the original network. Open **OptiSigns** again and verify **Online** in Screens.",
        *_VERIFY_OPTS, (STATUS, PLAYER, STICK),
    ),
    "power_off": (
        "verify",
        "Bật nguồn trình phát và mở ứng dụng **OptiSigns**. Kiểm tra lại xem trạng thái trong **Screens** đã chuyển sang **Online** chưa.",
        "Power on the player, open **OptiSigns** and check for **Online** in **Screens**.",
        *_VERIFY_OPTS, (STATUS,),
    ),
    "power_ask": (
        "power",
        "Bạn báo {name} đang Offline. Hãy ghi lại thời điểm cập nhật cuối trong **Screens**. Trình phát có đang bật nguồn không?",
        "You reported {name} as Offline. Note its last update in **Screens**. Is the player powered on?",
        "Đã bật nguồn|Chưa bật", "Powered on|Powered off", (STATUS,),
    ),
    "network_ask": (
        "network",
        "Trên chính trình phát, kết nối mạng có hoạt động không?",
        "Does the internet connection work on the player itself?",
        "Mạng bình thường|Không có mạng", "Internet works|No internet", (STATUS,),
    ),
    "running_ask": (
        "running",
        "Thiết bị có mạng nhưng vẫn có thể Offline nếu ứng dụng bị đóng. **OptiSigns** có đang chạy trên trình phát không?",
        "The player can appear Offline if its app is closed. Is **OptiSigns** running on the player?",
        "Đang chạy|Chưa mở", "App running|App closed", (STATUS,),
    ),
    "running_off": (
        "verify",
        "Mở **OptiSigns** trên trình phát. Đợi ứng dụng cập nhật rồi kiểm tra **Screens** đã báo **Online** và nội dung đã phát.",
        "Open **OptiSigns** on the player. After it updates, check that **Screens** shows **Online** and content plays.",
        *_VERIFY_OPTS, (STATUS,),
    ),
    "outbound_it": (
        "verify",
        "Ứng dụng đang chạy và có mạng theo mô tả của bạn. Nhờ IT đối chiếu kết nối ra ngoài với hướng dẫn mạng của OptiSigns. Kiểm tra lại **Online** sau đó.",
        "Based on your report the app is running with internet access. Ask IT to review outbound access against the OptiSigns guide and recheck for **Online**.",
        *_VERIFY_OPTS, (STATUS, NETWORK),
    ),
    "content_empty": (
        "verify",
        "Mở **Screens → Edit**, chọn **Content Type** và gán đúng Asset hoặc Playlist. Lưu, rồi dùng **Preview** và kiểm tra màn hình thực tế.",
        "Open **Screens → Edit**, select **Content Type**, assign the intended Asset or Playlist and save. Check both **Preview** and the physical display.",
        *_VERIFY_OPTS, (CONTENT, PREVIEW),
    ),
    "content_ask": (
        "content",
        "Bạn báo {name} đang Online. Trong **Screens → Edit**, mục **Content Type** đang là Schedule, Playlist, Asset hay chưa gán?",
        "You reported {name} as Online. Under **Screens → Edit**, is **Content Type** set to Schedule, Playlist, Asset or unassigned?",
        "Schedule|Playlist|Asset|Chưa gán", "Schedule|Playlist|Asset|Unassigned", (CONTENT,),
    ),
    "events_ask": (
        "events",
        "{weekend_note}Lịch chạy theo giờ địa phương của màn hình. Có sự kiện nào phủ thời điểm bị đen không?",
        "{weekend_note}The schedule follows the screen’s local time. Is an event scheduled at the time it goes black?",
        "Có sự kiện|Không có sự kiện", "Active event|No event", (SCHEDULE,),
    ),
    "default_none": (
        "verify",
        "Khoảng trống trong lịch cùng **Default Content = None** có thể giải thích màn hình đen.\n- Mở **Schedule options → Default Content**, chọn **Asset** hoặc **Playlist** phù hợp và lưu.\n- Kiểm tra lại màn hình ngoài giờ có sự kiện, theo giờ địa phương của thiết bị.",
        "A schedule gap with **Default Content = None** can explain a black screen.\n- In **Schedule options → Default Content**, choose an **Asset** or **Playlist** and save.\n- Verify playback outside the event hours in the screen’s local time.",
        *_VERIFY_OPTS, (SCHEDULE, DEFAULT),
    ),
    "default_account": (
        "verify",
        "Kiểm tra **Global Default Content** của tài khoản. Nếu đang là None, chọn Asset hoặc Playlist cho lịch này và kiểm tra lại trong khoảng trống.",
        "Check **Global Default Content**. If it is None, choose an Asset or Playlist for this schedule and verify playback in the gap.",
        *_VERIFY_OPTS, (DEFAULT,),
    ),
    "default_ask": (
        "default",
        "Khi lịch trống, màn hình dùng nội dung mặc định. Trong **Schedule options**, **Default Content** đang đặt là gì?",
        "During a gap the screen uses its fallback. What is **Default Content** under **Schedule options**?",
        "None|Use Account Default|Asset|Playlist", "None|Use Account Default|Asset|Playlist", (DEFAULT,),
    ),
    "cdn_firewall": (
        "verify",
        "Nếu Preview đúng nhưng màn hình thực tế vẫn đen, có thể trình phát không tải được nội dung từ CDN. Nhờ IT đối chiếu danh sách miền OptiSigns, rồi kiểm tra phát lại trên thiết bị.",
        "If Preview works but the display stays black, the player may be unable to download CDN content. Ask IT to review the OptiSigns domain list, then verify playback on the device.",
        *_VERIFY_OPTS, (NETWORK,),
    ),
    "preview_bad": (
        "verify",
        "Kiểm tra nội dung đã chọn trong **Screens → Edit** và đúng khung giờ nếu dùng lịch. Sau khi điều chỉnh, so sánh **Preview** với thiết bị.",
        "Check the assignment in **Screens → Edit** and the event time if using a schedule. Compare **Preview** with the device after correcting the assignment.",
        *_VERIFY_OPTS, (CONTENT, PREVIEW),
    ),
    "preview_ask": (
        "preview",
        "Trong **Screens**, bấm **Preview** cho màn hình này. Bản xem trước có hiện đúng nội dung không?",
        "Click **Preview** for the screen in **Screens**. Does it show the expected content?",
        "Hiện đúng|Cũng đen", "Preview works|Also black", (PREVIEW,),
    ),
}


def normalize(text):
    plain = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in plain if not unicodedata.combining(c))))


def device_label(question):
    match = re.search(
        r"\b(?:màn hình|man hinh|thiết bị|thiet bi|screen|display|player)\s+"
        r"([\w -]{1,40}?)\s+(?:bị|bi|đang|dang|is|shows|đen|den|offline|online)\b",
        question, re.IGNORECASE,
    ) or re.search(r"\b(?:my|the) ([\w -]{1,32}?) (?:screen|display|player)\b", question, re.IGNORECASE)
    return match[1].strip() if match and normalize(match[1]) not in _LABEL_STOP else ""


class Guide:
    """Choose the next check from observations confirmed by the customer."""

    def __init__(self, state):
        self.state = state
        self.name = state["device"] or ("màn hình này" if state["vi"] else "this screen")

    def send(self, key, *, sources=None, **fmt):
        stage, vi, en, opts_vi, opts_en, default_sources = _STEPS[key]
        used = list(default_sources if sources is None else sources)
        self.state["stage"] = stage
        self.state["sources"] = list(dict.fromkeys([*self.state.get("sources", []), *used]))
        text = (vi if self.state["vi"] else en).format(name=self.name, **fmt)
        choices = opts_vi if self.state["vi"] else opts_en
        return {"text": text, "stage": stage, "suggestions": choices.split("|") if choices else [], "sources": used}, self.state

    def escalate(self):
        return self.send("handoff", sources=self.state.get("sources", [STATUS])[-3:])

    def pairing(self, has):
        if has("grey|disabled|mo di|bi mo|khong bam|bi khoa"):
            return self.send("pair_disabled")
        if has("tu choi|sai|invalid|rejected|case sensitive|verify the code"):
            return self.send("pair_rejected")
        return self.send("pair_ask")

    def ask_status(self, unsure):
        if unsure:
            return self.send("status_unsure")
        timing = ("Mình ghi nhận lỗi vào cuối tuần. " if self.state["vi"] else "I’ve noted the weekend timing. ") if self.state.get("weekend") else ""
        return self.send("status_ask", timing=timing)

    def offline(self):
        if self.state.get("power") is False:
            return self.send("power_off")
        if "power" not in self.state:
            return self.send("power_ask")
        if self.state.get("network") is False:
            return self.send("reconnect")
        if "network" not in self.state:
            return self.send("network_ask")
        if "running" not in self.state:
            return self.send("running_ask")
        return self.send("outbound_it" if self.state["running"] else "running_off")

    def online(self, firewall):
        if self.state.get("content") == "empty":
            return self.send("content_empty")
        if "content" not in self.state and "preview" not in self.state and not firewall:
            return self.send("content_ask")
        if self.state.get("content") == "schedule":
            if "gap" not in self.state:
                note = ("Vì lỗi xảy ra cuối tuần, hãy xem đúng ngày đó. " if self.state["vi"] else "Check the affected weekend day. ") if self.state.get("weekend") else ""
                return self.send("events_ask", weekend_note=note)
            if self.state["gap"]:
                default = self.state.get("default")
                if default == "none":
                    return self.send("default_none")
                if default == "account":
                    return self.send("default_account")
                if not default:
                    return self.send("default_ask")
        if self.state.get("preview") or firewall:
            return self.send("cdn_firewall")
        if self.state.get("preview") is False:
            return self.send("preview_bad")
        return self.send("preview_ask")


def collect_observations(state, has, yes, no):
    """Allow several answers in one message, e.g. power, network and app status."""
    stage = state.get("stage")
    if has("khong co su kien|khong co lich phat luc|ngoai gio|trong lich trong|no event|no events|between events|gap"):
        state.update(content="schedule", gap=True)
    elif has("co su kien|event scheduled|active event"):
        state.update(content="schedule", gap=False)
    if has("default content|noi dung mac dinh|schedule|lich phat|dung lich|theo lich") or (stage == "content" and has("lich")):
        state["content"] = "schedule"
    if has("default content|noi dung mac dinh") or stage == "default" or (state.get("gap") and has("none")):
        if has("none|de trong|khong co$|khong co noi dung mac dinh|(?:default content|noi dung mac dinh) (?:la )?khong co(?! su kien)") or no:
            state["default"] = "none"
        elif has("use account default|mac dinh tai khoan"):
            state["default"] = "account"
        elif has("playlist|asset"):
            state["default"] = "set"
    elif has("playlist|asset|danh sach phat") and not has("schedule|lich"):
        state["content"] = "direct"
    if has("chua gan|khong co noi dung(?! mac dinh)|unassigned|nothing assigned|stop playing"):
        state["content"] = "empty"

    if has(NO_NETWORK):
        state["network"] = False
    elif has("mang (?:van )?(?:binh thuong|tot|on|ok)|co mang|co internet|network works|internet works|connected to the internet"):
        state.update(power=True, network=True)
    if has("chua bat|mat nguon|khong co nguon|tat nguon|powered off|no power"):
        state["power"] = False
    elif has("da bat|co nguon|nguon (?:van |dang )?bat|powered on|power is on"):
        state["power"] = True
    if has("chua mo|app tat|app closed|not running"):
        state["running"] = False
    elif has("dang chay|da mo app|app running|app is open"):
        state.update(running=True, power=True)

    if stage in ("power", "network", "running") and (yes or no):
        state[stage] = yes
    if stage == "events" and (yes or no):
        state["gap"] = no
    if stage == "preview" or has("preview|xem truoc"):
        if yes or has("hien dung|xem duoc|preview works|looks correct"):
            state["preview"] = True
        elif no or has("cung den|preview black|also black|trong|blank"):
            state["preview"] = False


def diagnose(question, previous, lang=None):
    """Return (reply, next state) or None to let the normal search pipeline handle a topic."""
    # Keep the Vietnamese time preposition distinct from "đen" (black).
    q = normalize(re.sub(r"\bđến\b", "toi", question, flags=re.IGNORECASE))
    has = lambda pattern: bool(re.search(r"\b(?:" + pattern + r")\b", q))

    device = has("man hinh|thiet bi|dau phat|screen|display|tv|player|device|optistick")
    no_signal = has("khong co tin hieu|mat tin hieu|no signal") and not has("wi ?fi")
    network_failure = has(NO_NETWORK)
    black = has("black screen|blank screen|dark screen|man hinh den|khong hien thi|khong len hinh") or (
        device and (has("black|blank|dark|toi thui|khong phat|khong len|not playing|not showing|no content") or has(r"den(?! [0-9])"))
    )
    pairing = has("khong (?:the )?(?:ghep|pair)|ghep noi khong duoc|ma ghep (?:loi|sai)|can t pair|cannot pair|unable to pair|pairing (?:failed|issue|error)|invalid pairing code")
    offline = has("offline|off line|offine|ngoai tuyen|mat ket noi|disconnected|not online|khong online")
    online = has("online|on line|truc tuyen|da ket noi")
    generic = device and has("loi|co van de|khong hoat dong|hong|truc trac|gap su co|khong chay|bi treo|not working|problem|issue|broken")

    if previous.get("stage") in ("resolved", "handoff"):
        previous = {}
    if not previous and not (black or pairing or (device and (no_signal or network_failure)) or ((device or has("optisigns|bi mat ket noi")) and offline) or generic):
        return None
    if not previous and has("how often|how frequently|bao lau|how do i prevent|how do i avoid"):
        return None
    if previous and has("doi chu de|cau hoi khac|new topic|stop diagnosis|dung chan doan"):
        return None

    vi = (lang == "vi") if lang in ("vi", "en") else previous.get("vi", bool(re.search(r"[À-ỹ]", question)) or has("man hinh|thiet bi|ghep noi|khong|bi den|dau phat"))
    label = device_label(question)
    if label and previous.get("device") and label != previous["device"]:
        previous = {}
    state = {**previous, "vi": vi, "device": label or previous.get("device", "")}
    stage, guide = state.get("stage"), Guide(state)

    if stage and has("not fixed|not resolved|unresolved|chua het loi|chua khac phuc|chua giai quyet"):
        return guide.escalate()
    if stage and has("da khac phuc|da xong|het loi|da giai quyet|fixed|resolved|it works now"):
        return guide.send("resolved")
    if stage == "verify" and has("van|chua duoc|still|not fixed|khong duoc"):
        return guide.escalate()
    if pairing or (stage == "pair" and has("code|ma|add screen|nut")):
        return guide.pairing(has)
    if no_signal:
        return guide.send("no_signal")
    if stage == "symptom" and has("bi den|black|blank"):
        black = True
    if generic and not (black or offline or online or network_failure) and not stage:
        return guide.send("symptom")

    unsure = has("khong ro|chua ro|khong biet|chua biet|not sure|don t know|unknown|o dau|xem the nao|where do i|where can i")
    no = q in ("khong", "chua", "no", "nope")
    yes = q in ("co", "roi", "da", "yes", "ok", "dung", "dung roi")
    if previous and not (black or pairing or offline or online or unsure) and (
        has("how do i|lam sao de|huong dan|cach tao|what is|youtube|bao gia|gia goi|pricing")
        or ("?" in question and not has("kiem tra|o dau|where|the nao|chu nhat|thu bay|weekend"))
    ):
        return None

    status_unknown = has("not offline|khong offline") or (unsure and not has("default content|noi dung mac dinh|preview"))
    if (offline != online and not status_unknown) or has("not online|khong online"):
        state["status"] = "offline" if offline else "online"
    weekend = has("cuoi tuan|thu bay|chu nhat|weekends?|saturdays?|sundays?")
    if weekend:
        state["weekend"] = True

    collect_observations(state, has, yes, no)
    if network_failure and state.get("power") is not False:
        return guide.send("reconnect")
    if stage and not (black or offline or online or generic or yes or no or unsure or weekend) and state == previous:
        return guide.escalate() if has("van gap loi|van bi|still not working|ho tro|contact support") else None
    if unsure and stage and state.get("unsure_at") == stage:
        return guide.escalate()
    if unsure:
        state["unsure_at"] = stage

    if "status" not in state:
        return guide.ask_status(unsure and stage == "status")
    return guide.offline() if state["status"] == "offline" else guide.online(has("cdn|firewall|tuong lua"))
