import customtkinter as ctk
import threading
import sys
import json
import os
import time
import requests
##import ddddocr
import uuid
import hashlib
import logging
import base64
import shutil
from datetime import datetime, timedelta, timezone 
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from concurrent.futures import ThreadPoolExecutor
from webdriver_manager.chrome import ChromeDriverManager
import dateutil.parser 
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
# -------------------------------------------------------------------------
# 配置与常量
# -------------------------------------------------------------------------

COLOR_THEMES = {
    "🔵 经典蓝 (Blue)": {
        "main": "#0f172a", "sidebar": "#1e293b", "card": "#172554", "input": "#1e293b",
        "btn": "#3b82f6", "hover": "#2563eb", "text": "white", "neutral": "#64748b", "neutral_hover": "#475569"
    },
    "🟢 极光绿 (Green)": {
        "main": "#052e16", "sidebar": "#064e3b", "card": "#065f46", "input": "#064e3b",
        "btn": "#10b981", "hover": "#059669", "text": "white", "neutral": "#065f46", "neutral_hover": "#047857"
    },
    "🔴 熔岩红 (Red)": {
        "main": "#2a0a0a", "sidebar": "#450a0a", "card": "#5c1414", "input": "#450a0a",
        "btn": "#ef4444", "hover": "#dc2626", "text": "white", "neutral": "#7f1d1d", "neutral_hover": "#991b1b"
    },
    "🟠 活力橙 (Orange)": {
        "main": "#2a1805", "sidebar": "#431407", "card": "#582208", "input": "#431407",
        "btn": "#f97316", "hover": "#ea580c", "text": "white", "neutral": "#7c2d12", "neutral_hover": "#9a3412"
    },
    "🟣 幻影紫 (Purple)": {
        "main": "#1e1b4b", "sidebar": "#2e1065", "card": "#4c1d95", "input": "#2e1065",
        "btn": "#8b5cf6", "hover": "#7c3aed", "text": "white", "neutral": "#4c1d95", "neutral_hover": "#5b21b6"
    },
    "🌑 深空灰 (Dark)": {
        "main": "#000000", "sidebar": "#111111", "card": "#1f1f1f", "input": "#1a1a1a",
        "btn": "#333333", "hover": "#555555", "text": "gray85", "neutral": "#262626", "neutral_hover": "#404040"
    }
}

DEFAULT_THEME_KEY = "🔵 经典蓝 (Blue)"

DEFAULT_CONFIG = {
    "date": (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d"),
    "times": "20:00,21:00",
    "venue_id": "c4f06a7d-bb6b-4a2f-9626-7bebfc4f09ae",
    "fields": "场地13,场地12,场地14,场地8,场地9",
    "target_time": "22:00",
    "target_count": "1",
    "global_limit": "2",
    "min_cost": "30",
    "login_retries": "5",
    "pre_fire_ms": "400",
    "interval_ms": "50",
    "enable_ntp": True,
    "mode": "scheduled",
    "theme": DEFAULT_THEME_KEY,
    "accounts": [],
    "network_mode": "校内模式" # 新增
}

# 在 BadmintonBot 类外部或内部添加这个静态方法
def fetch_all_venue_types(headers, log_manager, network_mode="校内模式"):
    """支持校内/校外模式的场地类型获取函数"""
    try:
        # 动态确定域名
        domain = "gym-443.webvpn.sysu.edu.cn" if network_mode == "校外模式" else "gym.sysu.edu.cn"
        url = f"https://{domain}/api/venuetype/all"
        
        # 必须同步修改 Header 里的 Host
        headers_copy = headers.copy()
        headers_copy["Host"] = domain
        
        log_manager.log_system(f"🔄 正在从服务器 ({network_mode}) 获取场地信息...")
        
        # verify=False 是因为校外 VPN 的证书有时会被识别为不安全
        res = requests.get(url, headers=headers_copy, timeout=15, verify=False)
        
        if res.status_code == 200:
            try:
                data = res.json()
                log_manager.log_system(f"✅ 成功获取 {len(data)} 个场地类型数据。")
                return data
            except Exception as json_err:
                log_manager.log_system(f"❌ JSON解析失败: {json_err}")
                return []
        else:
            log_manager.log_system(f"❌ 获取失败: HTTP {res.status_code}，请检查网络模式")
            return []
            
    except Exception as e:
        log_manager.log_system(f"❌ 获取场地类型异常: {e}")
        return []
# --- Venue Data Manager ---
VENUE_DATA_FILE = "venue_data.json"
API_VENUE_TYPES = "/api/venuetype/all"

def load_venue_data(base_path):
    """从本地文件加载场地类型数据"""
    file_path = os.path.join(base_path, VENUE_DATA_FILE)
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return []
    return []

def save_venue_data(base_path, data):
    """将场地类型数据保存到本地文件"""
    file_path = os.path.join(base_path, VENUE_DATA_FILE)
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

# -------------------------------------------------------------------------
# 核心逻辑类 (LogManager, TimeSyncer, BadmintonBot)
# -------------------------------------------------------------------------

class LogManager:
    def __init__(self, ui_callback, action_name="System"):
        self.ui_callback = ui_callback
        self.lock = threading.Lock()
        self.thread_states = {} 
        self.throttle_threshold = 20 

        if getattr(sys, 'frozen', False):
            base_dir = os.path.join(os.getenv('APPDATA'), 'BadmintonPro')
        else:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            
        log_dir = os.path.join(base_dir, 'logs')
        os.makedirs(log_dir, exist_ok=True)

        filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{action_name}.log"
        self.log_path = os.path.join(log_dir, filename)

        self.file_logger = logging.getLogger('FileLogger')
        self.file_logger.setLevel(logging.INFO)
        if (self.file_logger.hasHandlers()):
            self.file_logger.handlers.clear()
            
        formatter = logging.Formatter('%(asctime)s - %(message)s')
        fh = logging.FileHandler(self.log_path, encoding='utf-8')
        fh.setFormatter(formatter)
        self.file_logger.addHandler(fh)
        
        self.log_system(f"📝 日志路径: {self.log_path}")

    def log_system(self, msg):
        full_msg = f"[SYSTEM] {msg}"
        self.ui_callback(full_msg)
        self.file_logger.info(full_msg)

    def log(self, netid, msg):
        full_msg = f"[{netid}] {msg}"
        with self.lock:
            state = self.thread_states.setdefault(netid, {'last_msg': None, 'count': 0})
            threshold = 10 if "监控中" in msg else self.throttle_threshold

            if msg == state['last_msg']:
                state['count'] += 1
                if state['count'] % threshold == 0:
                    summary = f"[{netid}] ...重复中，共 {state['count']} 次"
                    self.ui_callback(summary)
                    self.file_logger.info(summary)
                return

            if state['count'] > 0:
                summary = f"[{netid}] ⬆️ 重复结束，共 ({state['count']}次)"
                self.ui_callback(summary)
                self.file_logger.info(summary)
            
            self.ui_callback(full_msg)
            self.file_logger.info(full_msg)
            state['last_msg'] = msg
            state['count'] = 0

class TimeSyncer:
    def __init__(self):
        self.offset = 0.0 

    def sync(self, session=None, network_mode="校内模式"):
        try:
            domain = "gym-443.webvpn.sysu.edu.cn" if network_mode == "校外模式" else "gym.sysu.edu.cn"
            url = f"https://{domain}/api/venue/available-slots/range"
            
            start_time = time.time()
            last_server_ts = None
            detected_offsets = []
            
            local_session = session if session else requests.Session()
            
            # 校外模式必须关闭 SSL 验证 (verify=False)
            while (time.time() - start_time) < 4.0:
                if len(detected_offsets) >= 3: break
                t1 = time.time()
                try:
                    resp = local_session.get(url, timeout=1.5, verify=False, headers={'Connection': 'keep-alive'})
                    t2 = time.time()
                    date_str = resp.headers.get('Date')
                    if date_str:
                        current_server_ts = dateutil.parser.parse(date_str).timestamp()
                        if last_server_ts is not None and current_server_ts > last_server_ts:
                            calculated_offset = current_server_ts - ((t1 + t2) / 2)
                            detected_offsets.append((t2 - t1, calculated_offset))
                        last_server_ts = current_server_ts
                except: pass
                time.sleep(0.05)
            
            if not session: local_session.close()

            if detected_offsets:
                detected_offsets.sort(key=lambda x: x[0])
                self.offset = sum(x[1] for x in detected_offsets[:3]) / len(detected_offsets[:3])
                return self.offset
            return 0.0
        except: return 0.0

time_syncer = TimeSyncer()

class BadmintonBot:
    # 修改参数列表，增加 login_semaphore=None
    def __init__(self, account_config, global_config, log_manager, index=0, 
                 shared_counts=None, shared_in_flight=None, shared_lock=None, 
                 success_callback=None, completion_callback=None, login_semaphore=None):
        self.netid = account_config['netid']
        self.password = account_config['password']
        self.config = global_config
        self.log_manager = log_manager 
        self.index = index 
        self.shared_counts = shared_counts if shared_counts is not None else {}
        self.shared_in_flight = shared_in_flight if shared_in_flight is not None else {}
        self.shared_lock = shared_lock if shared_lock is not None else threading.Lock()
        self.success_callback = success_callback 
        self.completion_callback = completion_callback
        
        # 【新增】存储信号量，如果没有传则创建一个不限制的（兼容旧逻辑）
        self.login_semaphore = login_semaphore if login_semaphore else threading.Semaphore(999)

        self.session = requests.session()
        self.stop_flag = False
        self.driver = None

        self.network_mode = self.config.get('network_mode', '校内模式')
        self.base_domain = "gym-443.webvpn.sysu.edu.cn" if self.network_mode == "校外模式" else "gym.sysu.edu.cn"
        self.base_url = f"https://{self.base_domain}"

        self.headers_gym = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            "Accept": "application/json, text/plain, */*", 
            "Host": self.base_domain, 
            "Origin": self.base_url, 
            "Referer": f"{self.base_url}/"
        }
        self.data_callback = None


    def get_my_bookings(self, is_waitlist=False):
        """获取我的预约列表 (支持区分订单和候补)"""
        # 搜索范围：过去3天到未来14天
        start_date = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")
        end_date = (datetime.now() + timedelta(days=14)).strftime("%Y-%m-%d")
        
        # 根据 is_waitlist 参数构造 URL
        wait_param = "true" if is_waitlist else "false"
        url = f"{self.base_url}/api/BookingRequestVenue?startDate={start_date}&endDate={end_date}&waitingList={wait_param}"
        
        try:
            # 必须确保 Header 里有 Token，如果没有则需要外部先 login
            res = self.session.get(url, headers=self.headers_gym, timeout=10, verify=False)
            if res.status_code == 200:
                return res.json()
            else:
                self.log(f"⚠️ 获取{'候补' if is_waitlist else '订单'}列表失败: {res.status_code}")
                return []
        except Exception as e:
            self.log(f"⚠️ 获取列表网络错误: {e}")
            return []

    def smart_cancel(self, full_venue, order_date, target_time):
        """智能退订 (支持订单和候补)"""
        if "Authorization" not in self.headers_gym:
            if not self.login(auto_close=False): 
                return False, "登录失败"
            
        self.log(f"🔍 正在云端查找: 日期:{order_date} 场地:{full_venue}...")
        
        # 获取所有类型 (waitlist=False 查订单, waitlist=True 查候补)
        # 为了保险起见，我们两个都查一遍
        orders = self.get_my_bookings(is_waitlist=False)
        waitlist = self.get_my_bookings(is_waitlist=True)
        all_bookings = orders + waitlist
        
        real_uuid = None
        
        for b in all_bookings:
            # 状态匹配: Accepted 为订单，Pending/WaitingList 为候补
            status = b.get('Status')
            if status not in ['Accepted', 'WaitingList', 'Pending']: continue
            
            # 场地名匹配
            # 如果是候补，full_venue 传入的是 Description (同步时处理过)，b['Description']
            # 如果是订单，full_venue 传入的是 VenueName，b['VenueName']
            server_name = b.get('VenueName') or b.get('Description')
            
            # 简单模糊匹配：因为候补时我们可能没有精确的场地号，只有场馆名
            if full_venue not in str(server_name) and str(server_name) not in full_venue:
                continue

            # 时间转换
            server_utc_time_str = b.get('StartDateTime')
            try:
                dt_utc = dateutil.parser.isoparse(server_utc_time_str)
                dt_cst = dt_utc.astimezone(timezone(timedelta(hours=8)))
                cst_date = dt_cst.strftime("%Y-%m-%d")
                cst_time = dt_cst.strftime("%H:%M")
            except: continue 
            
            if order_date == cst_date and target_time == cst_time:
                real_uuid = b.get('Identity')
                self.log(f"✅ 找到对应记录: {status} | ID: {real_uuid}")
                break
            
        if real_uuid:
            return self.cancel_booking(real_uuid)
        else:
            return False, "未找到匹配的云端记录"

    def check_mission_complete(self):
        try:
            # 获取全局上限，例如 2
            limit = int(self.config.get('global_limit', 999))
            # 获取所有目标时间段，例如 ['20:00', '21:00']
            target_times = self.config.get('times', [])
            
            if not target_times: return False
            
            # 检查每一个目标时间段的成功数
            for t in target_times:
                # 如果有任何一个时间段还没抢够，就说明任务没完成
                if self.shared_counts.get(t, 0) < limit:
                    return False
            
            # 只有所有时间段都 >= limit 才会走到这里
            return True
        except:
            return False
        
    def log(self, msg):
        if self.log_manager: self.log_manager.log(self.netid, msg)
        else: print(f"[{self.netid}] {msg}")

    def close_driver(self):
        if self.driver:
            try: self.driver.quit()
            except: pass
            self.driver = None

    def login(self, auto_close=True):
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.common.exceptions import TimeoutException

        # 【核心修改】整个登录过程受信号量控制
        # 只有获取到信号量的线程，才会启动浏览器。
        # 一旦函数结束（无论成功失败），with 语句会自动释放信号量，让下一个排队的账号开始登录。
        with self.login_semaphore:
            try: 
                max_retries = int(self.config.get('login_retries', 5))
            except: 
                max_retries = 5
            
            need_visible_mode = False 
            
            attempt = 0
            while True:
                if self.stop_flag: 
                    self.log("🛑 登录中止")
                    return False
                
                attempt += 1
                if max_retries > 0 and attempt > max_retries: 
                    self.log(f"❌ 放弃登录")
                    return False
                
                mode_str = " (窗口模式)" if need_visible_mode else " (静默模式)"
                suffix = " (无限)" if max_retries == 0 else f"/{max_retries}"
                self.log(f"登录 ({attempt}{suffix}){mode_str}...")
                
                options = webdriver.ChromeOptions()
                options.add_argument('--disable-gpu')
                options.add_argument("--no-sandbox")
                options.add_argument("--log-level=3")
                
                # if not need_visible_mode:
                #    options.add_argument("--headless")
                
                if getattr(sys, 'frozen', False):
                    base_path = os.path.join(os.getenv('APPDATA'), 'BadmintonPro')
                else:
                    base_path = os.path.dirname(os.path.abspath(__file__))
                
                if not os.path.exists(base_path):
                    os.makedirs(base_path)

                local_driver = os.path.join(base_path, 'chromedriver.exe')

                try:
                    service = None
                    if os.path.exists(local_driver):
                        # self.log(f"✅ 检测到本地驱动，直接使用: {local_driver}")
                        service = Service(executable_path=local_driver)
                    else:
                        self.log("⬇️ 本地缺失驱动，正在自动下载...")
                        try:
                            downloaded_path = ChromeDriverManager().install()
                            shutil.copy(downloaded_path, local_driver)
                            service = Service(executable_path=local_driver)
                        except Exception as e:
                            self.log(f"❌ 自动下载/复制失败: {e}")
                            if 'downloaded_path' in locals() and downloaded_path:
                                service = Service(executable_path=downloaded_path)
                            else:
                                return False

                    self.driver = webdriver.Chrome(service=service, options=options)
                    
                    self.driver.get(f"{self.base_url}/index.html")
                    wait = WebDriverWait(self.driver, 15)
                    
                    # 1. 输入 NetID
                    netid_input = wait.until(EC.presence_of_element_located((By.XPATH, "//input[@placeholder='请输入 NetID']")))
                    netid_input.clear()
                    netid_input.send_keys(self.netid)
                    
                    # 2. 输入密码
                    pass_input = self.driver.find_element(By.XPATH, "//input[@placeholder='请输入密码']")
                    pass_input.clear()
                    pass_input.send_keys(self.password)
                    
                    # 3. 验证码
                    captcha_inputs = self.driver.find_elements(By.XPATH, "//input[@placeholder='请输入验证码']")
                    has_captcha = len(captcha_inputs) > 0 and captcha_inputs[0].is_displayed()
                    
                    if has_captcha:
                        if not need_visible_mode:
                            self.log("⚠️ 检测到验证码！正在切换到窗口模式供手动输入...")
                            need_visible_mode = True
                            self.close_driver()
                            continue 
                        else:
                            self.log("⏳ 请在弹出的浏览器中手动输入验证码并点击登录...")
                            long_wait = WebDriverWait(self.driver, 120) 
                            try:
                                long_wait.until(EC.url_contains(f"{self.base_domain}"))
                                self.log("✅ 检测到手动登录成功")
                            except TimeoutException:
                                self.log("❌ 手动登录超时 (2分钟未完成)")
                                self.close_driver(); continue
                    else:
                        # self.log("正在点击登录按钮...")
                        login_btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.para-widget-account-psw__login-button")))
                        login_btn.click()
                        
                        try:
                            wait.until(EC.url_contains(f"{self.base_domain}"))
                        except TimeoutException:
                            curr = self.driver.current_url
                            if "cas.sysu.edu.cn" in curr:
                                self.log("⚠️ 自动登录未跳转，可能需要验证码。切换窗口模式重试...")
                                need_visible_mode = True
                                self.close_driver()
                                continue
                            else:
                                self.log(f"❌ 跳转超时: {curr}")
                                self.close_driver(); continue

                    auth_data = None
                    for _ in range(40):
                        try:
                            auth_data = self.driver.execute_script("return localStorage.getItem('scientia-session-authorization');")
                            if auth_data: break
                        except: pass
                        time.sleep(0.5)

                    if not auth_data: 
                        self.log(f"⚠️ 无法获取 Token (LocalStorage 为空)")
                        self.close_driver(); continue 
                    
                    token_json = json.loads(auth_data)
                    token = token_json.get('access_token')
                    if not token:
                        self.log("❌ Token 格式错误")
                        self.close_driver(); continue

                    try:
                        payload_b64 = token.split('.')[1]
                        payload_b64 += '=' * (4 - len(payload_b64) % 4)
                        jwt_data = json.loads(base64.urlsafe_b64decode(payload_b64).decode('utf-8'))
                        
                        self.user_uuid = None
                        for key, value in jwt_data.items():
                            if isinstance(value, str) and len(value) == 36 and value.count('-') == 4:
                                self.user_uuid = value
                                break
                        if not self.user_uuid: self.user_uuid = jwt_data.get('sub')

                        if not self.user_uuid:
                            self.log("❌ 无法提取 UUID")
                            self.close_driver(); continue
                    except Exception as e: 
                        self.log(f"❌ JWT 解析异常: {e}")
                        self.close_driver(); continue

                    cookies = "; ".join([f"{c['name']}={c['value']}" for c in self.driver.get_cookies()])
                    self.headers_gym.update({
                        "Authorization": f"Bearer {token}", 
                        "Content-Type": "application/json", 
                        "Cookie": cookies
                    })
                    
                    self.log(f"✅ 登录成功 (用户ID: {self.user_uuid[:8]}...)")
                    if auto_close: self.close_driver()
                    return True 

                except Exception as e: 
                    self.log(f"⚠️ 登录过程出错: {str(e)[:100]}")
                    self.close_driver(); continue
                
    def gen_token(self, identity):
        timestamp = str(int(time.time()))
        raw_str = f"SYSUBOOKING-{identity}{timestamp}"
        signature = hashlib.md5(raw_str.encode('utf-8')).hexdigest()
        return f"{signature}.{timestamp}.null"

    def get_field_info(self, timeout=3.0, report_status=False, include_full=False):
##        target_times = self.config.get('times', [])
##        if report_status: self.log(f"正在检索时段 {target_times}")
        venue_id = self.config.get('venue_id', "c4f06a7d-bb6b-4a2f-9626-7bebfc4f09ae")
        start_date = datetime.now().strftime("%Y-%m-%d")
        end_date = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")
        url = f"{self.base_url}/api/venue/available-slots/range?venueTypeId={venue_id}&start={start_date}&end={end_date}"
        
        try:
            res = self.session.get(url, headers=self.headers_gym, timeout=timeout, allow_redirects=False, verify=False)
            if res.status_code != 200: return []
            
            data = res.json()
            available = []
            target_date = self.config['date']
            target_times = self.config['times'] # 如 ['19:00', '20:00']
            global_limit = int(self.config.get('global_limit', 999))
            
            # --- 核心逻辑：时段错位优先级 ---
            # 账号0: [19:00, 20:00], 账号1: [20:00, 19:00]
            t_len = len(target_times)
            if t_len > 1:
                shift_t = self.index % t_len
                prio_times = target_times[shift_t:] + target_times[:shift_t]
            else:
                prio_times = target_times

            for item in data:
                bookable_slots = []
                for ts in item['Timeslots']:
                    start_t = ts['Start']
                    if ts['Date'] == target_date and start_t in target_times:
                        # --- 核心逻辑：动态过滤满额时段 ---
                        # 计算：已成功 + 正在请求中
                        with self.shared_lock:
                            current_total = self.shared_counts.get(start_t, 0) + self.shared_in_flight.get(start_t, 0)
                        
                        if current_total < global_limit:
                            if include_full or ts['AvailableCapacity'] > 0:
                                bookable_slots.append(ts)

                if bookable_slots: 
                    # 按照错位后的优先级对场地内的时段排序
                    bookable_slots.sort(key=lambda x: prio_times.index(x['Start']) if x['Start'] in prio_times else 999)
                    
                    available.append({
                        "VenueId": item["VenueId"], 
                        "VenueName": item["VenueName"], 
                        "TimeSlots": bookable_slots
                    })
            
            # 场地顺序排序
            preferred_fields = self.config['fields']
            field_rank_map = {name: i for i, name in enumerate(preferred_fields)}
            available.sort(key=lambda x: next((field_rank_map[p] for p in field_rank_map if p in x["VenueName"]), 999))
            
            if report_status:
                now_str = datetime.now().strftime('%H:%M:%S')
                if available:
                    # 显示当前账号最优先关注的时段
                    self.log(f"👀 [{now_str}] 监控中... (优先时段: {prio_times[0]})")
            return available

        except Exception as e:
            return []

    def book_venue(self, booking_info):
        if not hasattr(self, 'user_uuid'): return False
        
        url = f"{self.base_url}/api/BookingRequestVenue"
        target_slot = booking_info["TimeSlots"][0] 
        slot_time_str = target_slot['Start']
        global_limit = int(self.config.get('global_limit', 999))

        # --- 核心逻辑：软锁定预扣 ---
        with self.shared_lock:
            current_success = self.shared_counts.get(slot_time_str, 0)
            current_inflight = self.shared_in_flight.get(slot_time_str, 0)
            
            if (current_success + current_inflight) >= global_limit:
                return False # 该时段已抢满或已有足够的人正在抢
            
            # 增加正在请求中的计数
            self.shared_in_flight[slot_time_str] = current_inflight + 1

        # 构造负载
        local_identity = str(uuid.uuid4())
        payload = {
            "Identity": local_identity,
            "BookingId": self.gen_token(local_identity),
            "VenueTypeId": self.config.get('venue_id', "c4f06a7d-bb6b-4a2f-9626-7bebfc4f09ae"),
            "VenueBookings": [{"VenueId": booking_info["VenueId"], "VenueName": booking_info["VenueName"], "TimeSlots": [target_slot]}], 
            "Participants": [], "Status": "Accepted", "Description": "AutoBooking",
            "CreatedAt": datetime.utcnow().replace(microsecond=0).isoformat() + 'Z',
        }
        
        try:
            # 发起请求
            res = self.session.post(url, headers=self.headers_gym, json=payload, timeout=5, verify=False)
            res_json = res.json()
            
            # --- 核心逻辑：释放锁定 ---
            with self.shared_lock:
                self.shared_in_flight[slot_time_str] -= 1

            if res_json.get("Code") == 200:
                self.log(f"🏆 SUCCESS: {booking_info.get('VenueName')} ({slot_time_str})")
                with self.shared_lock:
                    self.shared_counts[slot_time_str] = self.shared_counts.get(slot_time_str, 0) + 1
                
                if self.success_callback:
                    self.success_callback(self.netid, booking_info.get('VenueName'), slot_time_str, booking_info.get('VenueName'), target_slot.get('Date'))
                return True
            else:
                if "系统繁忙" in str(res_json.get("Result")):
                    return "BUSY" 
                return False
        except Exception as e: 
            # 发生异常也要释放锁定
            with self.shared_lock:
                if slot_time_str in self.shared_in_flight:
                    self.shared_in_flight[slot_time_str] = max(0, self.shared_in_flight[slot_time_str] - 1)
            return False
        
    def book_waiting_list(self, target_time_str):
        """发起候补请求 (Debug版)"""
        if not hasattr(self, 'user_uuid'): 
            self.log("❌ 候补失败: 未获取到 User UUID")
            return False
        
        target_date = self.config['date']
        # 清理一下时间字符串，去除可能存在的空格
        clean_time_str = target_time_str.strip()
        
        try:
            # 尝试解析时间
            start_dt = datetime.strptime(f"{target_date} {clean_time_str}", "%Y-%m-%d %H:%M")
            end_dt = start_dt + timedelta(hours=1)
            slot_info = {
                "Date": f"{target_date}T00:00:00.000Z",
                "Start": clean_time_str,
                "End": end_dt.strftime("%H:%M")
            }
        except Exception as e:
            self.log(f"❌ 候补时间解析错误: '{target_date} {target_time_str}' -> {e}")
            return False

        venue_id = self.config.get('venue_id')
        if not venue_id:
            self.log("❌ 候补失败: VenueID 为空")
            return False

        local_identity = str(uuid.uuid4())
        
        payload = {
            "Identity": local_identity,
            "BookingId": self.gen_token(local_identity),
            "UserId": self.netid,
            "VenueTypeId": venue_id,
            "VenueBookings": [{"VenueId": None, "VenueName": None, "TimeSlots": [slot_info]}], 
            "Participants": [], "Status": "WaitingList", "Description": f"候补排队",
            "CreatedAt": datetime.utcnow().replace(microsecond=0).isoformat() + 'Z',
            "ActionedBy": self.netid
        }
        
        url = f"{self.base_url}/api/BookingRequestVenue"
        
        try:
            res = self.session.post(url, headers=self.headers_gym, json=payload, timeout=5, verify=False)
            res_json = res.json()
            
            if res_json.get("Code") == 200:
                result_status = res_json.get("Result", {}).get("Status")
                if result_status in ["Pending", "WaitingList"]:
                    self.log(f"🛡️ 候补成功: {clean_time_str}")
                    with self.shared_lock:
                        self.shared_counts[clean_time_str] = self.shared_counts.get(clean_time_str, 0) + 1
                    
                    if self.success_callback:
                        self.success_callback(self.netid, "候补队列", clean_time_str, "候补排队(待转正)", target_date)
                    return True
            
            # 错误处理
            err_msg = str(res_json.get("Result", "")) + str(res_json.get("Message", ""))
            err_msg_lower = err_msg.lower()
            
            keywords = ["已", "exist", "duplicate", "limit", "reached"]
            if any(k in err_msg_lower for k in keywords):
                # self.log(f"ℹ️ 已在候补队列: {clean_time_str}")
                return "ALREADY"
            
            # 如果失败了，打印一下原因以便调试
            # self.log(f"候补请求被拒: {clean_time_str} - {err_msg[:50]}")
            return False
            
        except Exception as e:
            self.log(f"❌ 候补网络/逻辑异常: {e}")
            return False

    def _fetch_balance_with_current_driver(self):
        try:
            # 修复：使用 f-string 注入正确的 WebVPN 域名到 JS 环境
            js_code = f"""
                var callback = arguments[0];
                var token = JSON.parse(localStorage.getItem('scientia-session-authorization')).access_token;
                fetch('{self.base_url}/api/Credit/Me', {{
                    method: 'GET',
                    headers: {{'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}}
                }})
                .then(res => res.json()).then(data => callback(data)).catch(err => callback(null));
            """
            self.driver.set_script_timeout(5)
            data = self.driver.execute_async_script(js_code)
            if data: return data.get("Credits", 0), data.get("CashWallet", 0), data.get("Name", "")
        except Exception as e: self.log(f"⚠️ 余额请求失败: {e}")
        return None, None, None

    def warm_up_connection(self):
        try: self.session.get(f"{self.base_url}/api/Credit/Me", headers=self.headers_gym, timeout=3)
        except: pass

    def get_balance(self, callback=None):
        if not self.login(auto_close=False): return 
        self.log("查余额 (JS模式)...")
        credits, cash, name = self._fetch_balance_with_current_driver()
        self.close_driver() 
        if credits is not None:
            self.log(f"💰 {name}: {credits} | {cash}")
            if callback: callback(credits, cash)
        else: self.log("❌ 无法获取余额")

    def run_speed_test(self, callback):
        if not self.login(auto_close=True): callback(None); return
        self.log("🧪 开始测速 (寻找靶子)")
        bookings = self.get_field_info(report_status=False, include_full=True)
        if not bookings: self.log("❌ 无可用场地"); callback(None); return
        target = bookings[0]
        self.log(f"🎯 靶子: {target['VenueName']}")
        intervals = [800, 500, 450, 400, 350, 300, 250, 200, 150, 100, 50]; safe_limit = 1000
        for interval in intervals:
            if self.stop_flag: break
            self.log(f"👉 测试: {interval}ms ...")
            failed = False
            for _ in range(3): 
                time.sleep(interval / 1000.0)
                res = self.book_venue(target)
                if res == "BUSY": failed = True; self.log(f"💥 触发繁忙! (在 {interval}ms)"); break
            if failed: break 
            else: safe_limit = interval; self.log(f"✅ {interval}ms 通过")
        final_recommend = safe_limit 
        self.log(f"🏁 测速结束。建议: {final_recommend}ms")
        callback(final_recommend) 
    

    def run(self):
        loop_counter = 0 
        if not self.login(auto_close=False): return
        if not hasattr(self, 'user_uuid'): return

        self.log("🔍 检查余额...")
        credits, cash, name = self._fetch_balance_with_current_driver()
        self.close_driver()
        if credits is not None:
            if self.data_callback: self.data_callback(credits, cash)
            try: min_cost = float(self.config.get('min_cost', 30))
            except: min_cost = 30
            if (credits + cash) < min_cost: self.log(f"🛑 余额不足 ({credits+cash} < {min_cost})"); return
        
        target_str = self.config.get("target_time", "22:00")
        try: target_h, target_m = map(int, target_str.split(":"))
        except: target_h, target_m = 22, 0
        now_dt = datetime.now()
        target_dt = now_dt.replace(hour=target_h, minute=target_m, second=0, microsecond=0)
        if target_dt < now_dt: target_dt += timedelta(days=1)
        target_ts = target_dt.timestamp()

        try: pre_fire_sec = float(self.config.get('pre_fire_ms', 400)) / 1000.0
        except: pre_fire_sec = 0.4
        try: interval_sec = float(self.config.get('interval_ms', 50)) / 1000.0
        except: interval_sec = 0.05
        enable_ntp = self.config.get('enable_ntp', True)

        if self.config['mode'] == 'scheduled':
            offset = time_syncer.offset if enable_ntp else 0.0
            self.log(f"⏳ 等待 {target_h:02d}:{target_m:02d} (Off:{offset*1000:.0f}ms)")
            while not self.stop_flag:
                now_ts = time.time() + offset
                time_left = target_ts - now_ts
                if time_left > 5: time.sleep(1); continue
                if time_left > 2: time.sleep(0.5); continue
                if time_left <= 2 and not hasattr(self, '_warmed_up'):
                    self.log("🔥 预热连接..."); self.warm_up_connection(); self._warmed_up = True
                if time_left <= pre_fire_sec:
                    self.log(f"🚀 启动 (剩余{time_left*1000:.0f}ms)"); break 
                time.sleep(0.01) 

        if self.stop_flag: return
        try: max_bookings = int(self.config.get("target_count", 1)) 
        except: max_bookings = 1
        current_success = 0 
        start_burst_time = time.time()
        
        enable_auto_wait = self.config.get('auto_wait', False)
        target_times = self.config.get('times', [])
        
        # 【新增】获取候补延迟时间
        try: wait_start_delay = float(self.config.get('auto_wait_delay', 3.0))
        except: wait_start_delay = 3.0
        
        # 【新增】记录当前账号已搞定的时段，防止重复操作
        my_booked_times = set()

        while not self.stop_flag:
            if self.check_mission_complete():
                self.log("🏁 全局目标已全部达成，正在退出...")
                if self.completion_callback: self.completion_callback()
                break 
            
            if current_success >= max_bookings: self.log("🏆 目标达成"); break
            loop_counter += 1
            elapsed = time.time() - start_burst_time
            now_ts = time.time() + (time_syncer.offset if enable_ntp else 0.0)
            time_until_target = target_ts - now_ts
            is_directly_mode = (self.config['mode'] == 'directly')

            should_silence = (not is_directly_mode) and (time_until_target > 0)
            if should_silence:
                dynamic_timeout = max(0.05, time_until_target - 0.01)
                is_report = False
            else:
                dynamic_timeout = 3.0
                is_report = (loop_counter == 1) or (loop_counter % 5 == 0)

            if elapsed > 15: loop_interval = 1.0 
            else: loop_interval = interval_sec

            bookings = self.get_field_info(timeout=dynamic_timeout, report_status=is_report)
            
            booked_in_this_loop = False
            if bookings:
                count = len(bookings)
                if count > 1:
                    shift = self.index % count
                    bookings = bookings[shift:] + bookings[:shift]

                for b in bookings:
                    if self.stop_flag: break
                    
                    # 【新增】如果这个时段我已经有了，就不要再去抢了
                    b_time = b['TimeSlots'][0]['Start']
                    if b_time in my_booked_times: continue

                    self.log(f"⚡ 抢: {b['VenueName']}")
                    result = self.book_venue(b)
                    if result is True: 
                        current_success += 1
                        booked_in_this_loop = True
                        my_booked_times.add(b_time) # 记录
                        if current_success >= max_bookings: break
                        time.sleep(0.2)
            
            # --- 自动候补逻辑 ---
            if enable_auto_wait and not booked_in_this_loop and current_success < max_bookings:
                # 【修改】判定条件：只有当运行时间超过了设定的 wait_start_delay 后，才允许发起候补
                if elapsed > wait_start_delay or is_directly_mode: 
                    for t_str in target_times:
                        if t_str in my_booked_times: continue

                        with self.shared_lock:
                            global_done = self.shared_counts.get(t_str, 0) + self.shared_in_flight.get(t_str, 0)
                            global_limit = int(self.config.get('global_limit', 999))
                        
                        if global_done < global_limit:
                            self.log(f"发起候补尝试: {t_str}") 
                            
                            res = self.book_waiting_list(t_str)
                            if res is True or res == "ALREADY":
                                if res == "ALREADY":
                                    self.log(f"⚠️ 已在候补队列中: {t_str}")
                                
                                current_success += 1
                                my_booked_times.add(t_str)
                                if current_success >= max_bookings: break
                                time.sleep(0.2)
                        else:
                            self.log(f"跳过候补 {t_str}: 全局已满 ({global_done}/{global_limit})")
            # ------------------
            if not booked_in_this_loop:
                if not bookings: self.log('无可用场地，持续监控/候补中...')
            
            time.sleep(loop_interval)


    def cancel_booking(self, booking_uuid):
        """执行退订操作 (长连接版：不自动关闭浏览器)"""
        # 检查是否已经登录（Header里有没有Token）
        if "Authorization" not in self.headers_gym:
            if not self.login(auto_close=False): 
                return False, "登录失败"
            
        url = f"{self.base_url}/api/BookingRequestVenue/{booking_uuid}"
        
        try:
            self.log(f"🗑️ 正在退订: {booking_uuid} ...")
            
            # 移除 Content-Type 以避免 500 错误
            temp_headers = self.headers_gym.copy()
            if "Content-Type" in temp_headers:
                del temp_headers["Content-Type"]
            
            # 使用 temp_headers 发送 DELETE 请求
            res = self.session.delete(url, headers=temp_headers, timeout=10, verify=False)
            
            if res.status_code in [200, 204]:
                self.log("✅ 退订成功")
                # 【关键修改】：这里不再关闭浏览器，以便后续操作复用 Session
                return True, "退订成功"
            else:
                self.log(f"❌ 退订失败: {res.status_code}")
                try: 
                    if res.text: self.log(f"Server: {res.text[:100]}")
                except: pass
                
                return False, f"状态码: {res.status_code}"
        except Exception as e:
            self.log(f"❌ 退订出错: {e}")
            return False, str(e)
# -------------------------------------------------------------------------
# UI 界面类 (App)
# -------------------------------------------------------------------------
class CollapsibleFrame(ctk.CTkFrame):
    def __init__(self, parent, title="", expanded=False):
        super().__init__(parent, fg_color="transparent")
        self.expanded = expanded
        self.title = title
        
        # 标题栏按钮
        self.toggle_btn = ctk.CTkButton(
            self, text=f"{'▼' if expanded else '▶'} {title}", 
            width=200, height=30, 
            fg_color="transparent", text_color=("gray10", "gray90"),
            anchor="w", command=self.toggle, font=ctk.CTkFont(size=13, weight="bold")
        )
        self.toggle_btn.pack(fill="x", pady=2)
        
        # 内容容器 (默认根据 expanded 状态决定是否显示)
        self.content_frame = ctk.CTkFrame(self, fg_color="transparent")
        if expanded:
            self.content_frame.pack(fill="x", padx=10, pady=5)

    def toggle(self):
        self.expanded = not self.expanded
        self.toggle_btn.configure(text=f"{'▼' if self.expanded else '▶'} {self.title}")
        if self.expanded:
            self.content_frame.pack(fill="x", padx=10, pady=5)
        else:
            self.content_frame.pack_forget()

class MultiSelectDialog(ctk.CTkToplevel):
    def __init__(self, parent, title, items_dict, selected_keys, callback):
        super().__init__(parent)
        self.title(title)
        self.geometry("400x500")
        self.callback = callback
        self.items_dict = items_dict # {"显示文本": "真实值/ID"}
        self.selected_keys = set(selected_keys) # 当前选中的真实值集合
        
        # 设为模态窗口 (禁止操作主界面)
        self.grab_set()
        self.focus_force()

        # 布局
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        
        # 滚动区域
        self.scroll_frame = ctk.CTkScrollableFrame(self)
        self.scroll_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        self.vars = {}
        
        # 生成复选框
        # items_dict: {display_name: value}
        if not items_dict:
            ctk.CTkLabel(self.scroll_frame, text="暂无数据").pack(pady=20)
        else:
            # 排序：尝试按数字排序优化体验
            sorted_keys = list(items_dict.keys())
            try:
                import re
                sorted_keys.sort(key=lambda x: int(re.search(r'\d+', x).group()) if re.search(r'\d+', x) else 999)
            except: pass

            for display_name in sorted_keys:
                value = items_dict[display_name]
                is_checked = value in self.selected_keys # 判断 value 是否在选中列表中
                # 特殊处理：如果是时段，display_name 就是 value (Start time)
                # 我们这里统一约定：外界传入的 items_dict 是 {显示名: 存储值}
                
                var = ctk.BooleanVar(value=is_checked)
                cb = ctk.CTkCheckBox(self.scroll_frame, text=display_name, variable=var)
                cb.pack(anchor="w", padx=5, pady=2, fill="x")
                self.vars[value] = var

        # 底部按钮
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.grid(row=1, column=0, sticky="ew", padx=10, pady=10)
        
        ctk.CTkButton(btn_frame, text="全选", width=80, fg_color="gray", command=self.select_all).pack(side="left")
        ctk.CTkButton(btn_frame, text="清空", width=80, fg_color="gray", command=self.deselect_all).pack(side="left", padx=10)
        ctk.CTkButton(btn_frame, text="确定", width=100, command=self.confirm).pack(side="right")

    def select_all(self):
        for var in self.vars.values(): var.set(True)

    def deselect_all(self):
        for var in self.vars.values(): var.set(False)

    def confirm(self):
        # 收集所有选中的 value
        result = [val for val, var in self.vars.items() if var.get()]
        self.callback(result)
        self.destroy()
            
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        
        # --- 1. 初始化路径和数据缓存 ---
        if getattr(sys, 'frozen', False): self.base_path = os.path.join(os.getenv('APPDATA'), 'BadmintonPro')
        else: self.base_path = os.path.dirname(os.path.abspath(__file__))
        if not os.path.exists(self.base_path): os.makedirs(self.base_path, exist_ok=True)
        
        self.config_file = os.path.join(self.base_path, "settings.json")
        self.orders_file = os.path.join(self.base_path, "orders.json")
        self.waitlist_file = os.path.join(self.base_path, "waitlist.json") # 【新增】
        
        self.log_manager = None 
        self.venue_data_cache = load_venue_data(self.base_path) 
        
        # --- 2. 状态/管理变量初始化 ---
        self.is_editing = False
        self.bots = []
        self.executor = None
        self.account_frames = []
        self.account_data_cache = []
        
        # 加载订单和候补数据
        self.orders_data_cache = self.load_json_data(self.orders_file)
        self.waitlist_data_cache = self.load_json_data(self.waitlist_file) # 【新增】
        
        self.shared_hourly_counts = {}
        
        # UI 绑定变量初始化
        self.sort_key = ctk.StringVar(value="默认排序")
        self.filter_key = ctk.StringVar(value="无筛选")
        self.filter_op = ctk.StringVar(value=">=")
        self.filter_val = ctk.StringVar(value="")
        self.is_all_selected = False
        self.ntp_var = ctk.BooleanVar(value=True)
        self.mode_var = ctk.StringVar(value="scheduled")

        # 订单选择变量
        self.selected_order_indices = set()       
        self.order_checkbox_vars = []             
        
        # 【新增】候补选择变量
        self.selected_waitlist_indices = set()
        self.waitlist_checkbox_vars = []

        self.selected_venue_type = ctk.StringVar() 
        self.available_time_slots = {}            
        self.available_fields = {}                
        self.selected_times_vars = []             
        self.selected_fields_vars = []

        self.hidden_venue_id = DEFAULT_CONFIG["venue_id"]

        # --- 3. 窗口配置 ---
        ctk.set_appearance_mode("Dark")
        self.geometry("1150x860") 
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # --- 4. 界面布局 ---
        self.setup_sidebar()
        self.setup_main_area() 

        # --- 5. LogManager ---
        self.log_manager = LogManager(self.log_to_ui, "System")
        
        # --- 6. 最终配置加载 ---
        self.load_config_to_ui()
        self.sync_server_time()

        self.after(500, self._update_venue_options) 
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def on_close(self):
        """窗口关闭时的回调"""
        try:
            self.save_config() # 强制保存当前勾选状态到 settings.json
        except:
            pass
        self.destroy() # 关闭窗口
        sys.exit(0)    # 彻底退出进程
    
    def load_json_data(self, filepath):
        """通用加载 JSON 数据"""
        if os.path.exists(filepath):
            try:
                with open(filepath, "r", encoding='utf-8') as f:
                    return json.load(f)
            except: return []
        return []

    # App.save_new_order 的新定义 (带日期和全称场地名，现在是5个参数)
    def save_new_order(self, netid, venue, time_slot, full_venue_name, order_date):
        """保存新订单到本地并刷新UI"""
        new_order = {
            "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "netid": netid,
            "venue": venue,         # 例如 "场地14"
            "time": time_slot,      # 例如 "20:00"
            "full_venue": full_venue_name, # 例如 "南校园新体育馆羽毛球场（学生）-场地14"
            "order_date": order_date       # 例如 "2025-12-12"
        }
        self.orders_data_cache.insert(0, new_order)
        try:
            with open(self.orders_file, "w", encoding='utf-8') as f:
                json.dump(self.orders_data_cache, f, indent=4, ensure_ascii=False)
        except Exception as e: print(f"Error saving order: {e}")
        self.after(0, self.refresh_order_list_ui)

    def sync_server_time(self):
        if not self.ntp_var.get(): 
            self.title(f"Badminton Pro v10.2 (本地时间)"); return
        try: self.btn_sync.configure(state="disabled", text="⏳...")
        except: pass
        # 修复：传入当前网络模式
        mode = self.network_mode_var.get()
        def _sync():
            offset = time_syncer.sync(network_mode=mode)
            self.after(0, lambda: self.update_sync_btn(offset))
        threading.Thread(target=_sync, daemon=True).start()
        
    def update_sync_btn(self, offset):
        try:
            self.btn_sync.configure(state="normal", text=f"⏱️ {offset*1000:.0f}ms")
            self.title(f"Badminton Pro v10.2 (Offset: {offset*1000:.0f}ms)")
        except: pass

    def run_calibration(self):
        if not self.account_data_cache: self.log_to_ui("⚠️ 请先添加账号"); return
        target_acc = next((acc for acc in self.account_data_cache if acc.get('enabled', True)), None)
        if not target_acc: self.log_to_ui("⚠️ 无启用账号"); return

        self.log_manager = LogManager(self.log_to_ui, "Calibration")
        self.log_manager.log_system("🧪 启动压力测试...")
        self.btn_calib.configure(state="disabled") 
        def on_finish(recommend_ms):
            self.btn_calib.configure(state="normal") 
            if recommend_ms:
                self.entry_interval_ms.delete(0, "end")
                self.entry_interval_ms.insert(0, str(recommend_ms))
                self.log_manager.log_system(f"✅ 已自动应用: {recommend_ms}ms")
            else: self.log_manager.log_system("⚠️ 测试未完成")
        def _run():
            try:
                temp_cfg = self.get_config_data()
                bot = BadmintonBot(target_acc, temp_cfg, self.log_manager)
                bot.run_speed_test(lambda ms: self.after(0, lambda: on_finish(ms)))
            except Exception as e:
                self.log_manager.log_system(f"❌ 线程崩溃: {e}")
                self.after(0, lambda: on_finish(None))
        threading.Thread(target=_run, daemon=True).start()

    # --- UI 布局构建 ---
    def setup_sidebar(self):
        # 1. 初始化数据存储
        self.selected_times_data = []
        self.selected_fields_data = []
        
        self.sidebar = ctk.CTkScrollableFrame(self, width=320, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        
        # Row 0: 标题
        self.lbl_title = ctk.CTkLabel(self.sidebar, text="⚙️ 全局设置", font=ctk.CTkFont(size=22, weight="bold"))
        self.lbl_title.grid(row=0, column=0, padx=20, pady=(30, 10))
        
        # Row 1: 网络模式切换
        self.mode_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.mode_frame.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 10))
        self.network_mode_var = ctk.StringVar(value="校内模式")
        self.rb_internal = ctk.CTkRadioButton(self.mode_frame, text="校内(直连)", variable=self.network_mode_var, value="校内模式", font=ctk.CTkFont(size=12), width=80)
        self.rb_internal.pack(side="left", padx=5)
        self.rb_external = ctk.CTkRadioButton(self.mode_frame, text="校外(VPN)", variable=self.network_mode_var, value="校外模式", font=ctk.CTkFont(size=12), width=80)
        self.rb_external.pack(side="left", padx=5)

        # Row 2: 更新场馆
        self.btn_update_venues = ctk.CTkButton(self.sidebar, text="🔄 更新所有场馆信息", command=self.update_venue_info, 
                                               fg_color="#006633", hover_color="#004d26")
        self.btn_update_venues.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 5))

        # 【修改】Row 3: 自动候补设置 (复选框 + 延迟时间)
        self.wait_config_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.wait_config_frame.grid(row=3, column=0, sticky="ew", padx=20, pady=(0, 10))
        
        self.auto_wait_var = ctk.BooleanVar(value=False)
        self.chk_auto_wait = ctk.CTkCheckBox(self.wait_config_frame, text="🛡 自动候补", variable=self.auto_wait_var, 
                                             font=ctk.CTkFont(size=12, weight="bold"), text_color="#f59e0b", width=85)
        self.chk_auto_wait.pack(side="left")
        
        ctk.CTkLabel(self.wait_config_frame, text="延迟(秒):", font=ctk.CTkFont(size=12)).pack(side="left", padx=(5, 2))
        self.entry_wait_delay = ctk.CTkEntry(self.wait_config_frame, width=50, height=24, border_width=1)
        self.entry_wait_delay.pack(side="left")
        # 默认给个 3.0 秒
        self.entry_wait_delay.insert(0, "3.0")

        # Row 4 & 5: 场馆选择
        ctk.CTkLabel(self.sidebar, text="🏟 场馆选择:", font=ctk.CTkFont(size=13)).grid(row=4, column=0, sticky="w", padx=20, pady=(5,0))
        venue_names = [v['Name'] for v in self.venue_data_cache] if self.venue_data_cache else ["请先更新场地信息"]
        if not self.selected_venue_type.get(): self.selected_venue_type.set(venue_names[0] if venue_names else "")
        self.opt_venue_select = ctk.CTkOptionMenu(self.sidebar, values=venue_names, variable=self.selected_venue_type, command=self.on_venue_selected)
        self.opt_venue_select.grid(row=5, column=0, padx=20, pady=(0, 10), sticky="ew")

        # Row 6 & 7: 日期选择
        self.date_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.date_frame.grid(row=6, column=0, sticky="ew", padx=20, pady=(5,0))
        ctk.CTkLabel(self.date_frame, text="📅 预定日期:", font=ctk.CTkFont(size=13)).pack(side="left")
        ctk.CTkButton(self.date_frame, text="自动(T+3)", width=70, height=22, 
                      font=ctk.CTkFont(size=11), fg_color="#475569", hover_color="#334155",
                      command=self.set_auto_date).pack(side="right")
        self.entry_date = ctk.CTkEntry(self.sidebar, corner_radius=10, height=35, border_width=1)
        self.entry_date.grid(row=7, column=0, padx=20, pady=(0, 10), sticky="ew")
        
        # Row 8 & 9: 定时启动
        ctk.CTkLabel(self.sidebar, text="⏳ 定时启动 (HH:MM):", font=ctk.CTkFont(size=13)).grid(row=8, column=0, sticky="w", padx=20, pady=(5,0))
        self.entry_target = ctk.CTkEntry(self.sidebar, corner_radius=10, height=35)
        self.entry_target.grid(row=9, column=0, padx=20, pady=(0, 10), sticky="ew")
        
        # 隐藏的旧输入框 (保留以防兼容性问题)
        self.entry_time = ctk.CTkEntry(self.sidebar); self.entry_time.grid_remove()
        self.entry_fields = ctk.CTkTextbox(self.sidebar); self.entry_fields.grid_remove()

        # Row 10 & 11: 时段
        ctk.CTkLabel(self.sidebar, text="⏰ 目标时段:", font=ctk.CTkFont(size=13)).grid(row=10, column=0, sticky="w", padx=20, pady=(5,0))
        self.btn_select_times = ctk.CTkButton(self.sidebar, text="已选 0 个时段 ▼", command=self.open_timeslot_dialog, fg_color="#334155", hover_color="#475569")
        self.btn_select_times.grid(row=11, column=0, sticky="ew", padx=20, pady=(0, 10))

        # Row 12, 13, 14: 场地
        ctk.CTkLabel(self.sidebar, text="🏸 目标场地:", font=ctk.CTkFont(size=13)).grid(row=12, column=0, sticky="w", padx=20, pady=(5,0))
        self.btn_select_fields = ctk.CTkButton(self.sidebar, text="已选 0 个场地 ▼", command=self.open_field_dialog, fg_color="#334155", hover_color="#475569")
        self.btn_select_fields.grid(row=13, column=0, sticky="ew", padx=20, pady=(0, 5))
        self.btn_refresh_fields = ctk.CTkButton(self.sidebar, text="🔄 联网获取场地列表", command=self._manual_refresh_fields, fg_color="#ea580c", hover_color="#c2410c", height=24, font=ctk.CTkFont(size=11))
        self.btn_refresh_fields.grid(row=14, column=0, sticky="ew", padx=40, pady=(0, 10))

        # Row 15, 16, 17: 其他参数
        self.create_dual_input(self.sidebar, 15, "global_limit", "🌍每小时场数上限", "count", "👤单号场数上限")
        self.create_dual_input(self.sidebar, 16, "login_retries", "🔄重试次数", "cost", "💰最低余额")
        self.create_dual_input(self.sidebar, 17, "pre_fire_ms", "⚡提前(ms)", "interval_ms", "⚡频率(ms)")
        
        # Row 18 & 19: 浏览器并发限制
        ctk.CTkLabel(self.sidebar, text="🌐浏览器并发限制:", font=ctk.CTkFont(size=13)).grid(row=18, column=0, sticky="w", padx=20, pady=(5,0))
        self.entry_browser_limit = ctk.CTkEntry(self.sidebar, corner_radius=10, height=35, border_width=1)
        self.entry_browser_limit.grid(row=19, column=0, padx=20, pady=(0, 10), sticky="ew")
        
        # Row 20: NTP
        self.chk_ntp = ctk.CTkCheckBox(self.sidebar, text="启用服务器时间校准", variable=self.ntp_var, command=self.sync_server_time)
        self.chk_ntp.grid(row=20, column=0, padx=20, pady=15, sticky="w")

        # Row 21: 模式
        self.frame_mode = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.frame_mode.grid(row=21, column=0, sticky="w", padx=20, pady=10)
        self.lbl_mode = ctk.CTkLabel(self.frame_mode, text="🚀 运行模式:", font=ctk.CTkFont(weight="bold")); self.lbl_mode.pack(anchor="w")
        self.rb_direct = ctk.CTkRadioButton(self.frame_mode, text="立即运行", variable=self.mode_var, value="directly"); self.rb_direct.pack(anchor="w", pady=5)
        self.rb_schedule = ctk.CTkRadioButton(self.frame_mode, text="定时启动", variable=self.mode_var, value="scheduled"); self.rb_schedule.pack(anchor="w")

        # Row 22 & 23: 主题
        self.lbl_theme = ctk.CTkLabel(self.sidebar, text="🎨 界面风格:", font=ctk.CTkFont(size=13))
        self.lbl_theme.grid(row=22, column=0, sticky="w", padx=20, pady=(10,0))
        self.theme_menu = ctk.CTkOptionMenu(self.sidebar, values=list(COLOR_THEMES.keys()), command=self.apply_custom_theme)
        self.theme_menu.grid(row=23, column=0, padx=20, pady=(0, 30), sticky="ew")

    def set_auto_date(self):
        """将日期设置为当前时间 + 3天"""
        auto_date = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
        self.entry_date.delete(0, "end")
        self.entry_date.insert(0, auto_date)
        self.save_config() # 自动保存一下

        

    def open_timeslot_dialog(self):
        """打开时段选择弹窗"""
        # 准备数据： {显示文本: 真实值} -> 对于时段，key=value
        items = {k: k for k in self.available_time_slots.keys()}
        
        def on_confirm(selected_list):
            self.selected_times_data = selected_list
            self.btn_select_times.configure(text=f"已选 {len(selected_list)} 个时段 ▼")

        MultiSelectDialog(self, "选择目标时段", items, self.selected_times_data, on_confirm)

    def open_field_dialog(self):
        """打开场地选择弹窗"""
        # 准备数据：{显示文本: 真实值(ID或Name)}
        # 注意：我们这里统一使用 Name 作为存储值，因为 ID 没法直观展示
        # available_fields: {Name: ID}
        # Dialog 需要 {Display: Value}
        # 我们用 Name 作为 Value 存储 (因为配置里存的是 Name)
        items = {name: name for name in self.available_fields.keys()}
        
        def on_confirm(selected_list):
            self.selected_fields_data = selected_list
            self.btn_select_fields.configure(text=f"已选 {len(selected_list)} 个场地 ▼")

        MultiSelectDialog(self, "选择目标场地", items, self.selected_fields_data, on_confirm)

    def _setup_scroll_isolation(self, widget):
        """
        让嵌套的滚动区域独立滚动，不带动父容器。
        绑定控件的所有组成部分（外壳、画布、内胆、滚动条）。
        """
        def _on_mousewheel(event):
            # Windows 下 delta/120 是标准步长，负号代表方向
            # 只有当内容确实比可视区域长时，才拦截滚动
            # (这里简单处理，直接拦截，保证体验一致性)
            widget._parent_canvas.yview_scroll(int(-1*(event.delta/120)), "units")
            return "break" # 阻止冒泡

        # 保存 handler 供子元素（复选框）使用
        widget.scroll_handler = _on_mousewheel

        # 1. 绑定画布 (Canvas) - 这是大部分背景区域
        widget._parent_canvas.bind("<MouseWheel>", _on_mousewheel, add="+")
        
        # 2. 绑定内部 Frame - 这是装复选框的容器
        widget._parent_frame.bind("<MouseWheel>", _on_mousewheel, add="+")
        
        # 3. 绑定垂直滚动条 - 鼠标放在滚动条上滚动时也要防冒泡
        if hasattr(widget, "_scrollbar"):
            widget._scrollbar.bind("<MouseWheel>", _on_mousewheel, add="+")
            
        # 4. 绑定控件本身 (外壳)
        widget.bind("<MouseWheel>", _on_mousewheel, add="+")
    # --- 场地/时段 UI 辅助函数 ---

    def _clear_timeslot_ui(self):
        """重置时段数据 (新版：只重置数据和按钮，不操作ScrollFrame)"""
        self.selected_times_vars = [] # 虽然新版不用这个了，为了兼容旧引用保留为空
        self.available_time_slots = {}
        self.selected_times_data = [] # 清空选中数据
        
        # 重置按钮文字
        if hasattr(self, 'btn_select_times'):
            self.btn_select_times.configure(text="已选 0 个时段 ▼")
        
    def _clear_field_ui(self):
        """重置场地数据 (新版：只重置数据和按钮，不操作ScrollFrame)"""
        self.selected_fields_vars = []
        self.available_fields = {}
        self.selected_fields_data = [] # 清空选中数据
        
        # 重置按钮文字
        if hasattr(self, 'btn_select_fields'):
            self.btn_select_fields.configure(text="已选 0 个场地 ▼")
        
        
    def _update_timeslot_selection(self, selected_venue):
        self.available_time_slots = {}
        if selected_venue.get('Schedules'):
            time_slots = selected_venue['Schedules'][0]['TimeSlots']
            
            # 1. 准备数据字典
            for slot in time_slots:
                self.available_time_slots[slot['Start']] = slot 
            
            # 2. 恢复已保存的选中项
            saved_times_str = self.entry_time.get().strip()
            saved_list = saved_times_str.split(",") if saved_times_str else []
            # 过滤掉不存在的时段
            self.selected_times_data = [t for t in saved_list if t in self.available_time_slots]
            
            # 3. 更新按钮文字
            self.btn_select_times.configure(text=f"已选 {len(self.selected_times_data)} 个时段 ▼")

    def _update_field_selection(self, venue_id):
        self._clear_field_ui()
        self.log_to_ui("🔍 正在联网获取场地列表...")
        
        # 修复：获取包含模式的配置
        current_cfg = self.get_config_data()
        
        def _fetch_fields():
            temp_bot = None
            try:
                temp_acc = next((acc for acc in self.account_data_cache if acc.get('enabled', True)), None)
                if not temp_acc:
                    self.after(0, lambda: self.log_to_ui("❌ 无法获取：请先启用至少一个账号"))
                    return
                
                temp_bot = BadmintonBot(temp_acc, current_cfg, LogManager(self.log_to_ui, "VenueFetch"))
                if not temp_bot.login(auto_close=False):
                    return
                
                search_date = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
                url = f"{temp_bot.base_url}/api/venue/available-slots/range?venueTypeId={venue_id}&start={search_date}&end={search_date}"
                
                # 修复：校外模式必须 verify=False
                res = temp_bot.session.get(url, headers=temp_bot.headers_gym, timeout=10, verify=False)
                # ... (此处接你原来的 res.status_code == 200 后面的处理逻辑) ...
                if res.status_code == 200:
                    data = res.json()
                    venue_fields = []
                    seen_ids = set()
                    current_venue_obj = next((v for v in self.venue_data_cache if v['Identity'] == venue_id), None)
                    parent_name = current_venue_obj['Name'] if current_venue_obj else ""
                    for item in data:
                        v_id = item.get('VenueId')
                        v_name_raw = item.get('VenueName', "")
                        if v_id and v_name_raw and v_id not in seen_ids:
                            clean_name = v_name_raw.replace(parent_name, "").strip(" -")
                            if not clean_name: clean_name = v_name_raw
                            venue_fields.append({'Identity': v_id, 'Name': clean_name})
                            seen_ids.add(v_id)
                    try:
                        import re
                        venue_fields.sort(key=lambda x: int(re.search(r'\d+', x['Name']).group()) if re.search(r'\d+', x['Name']) else 999)
                    except: pass
                    if current_venue_obj:
                        current_venue_obj['SubFields'] = venue_fields
                        save_venue_data(self.base_path, self.venue_data_cache)
                    self.after(0, lambda: self._add_fields_to_ui(venue_fields))
                    self.after(0, lambda: self.log_to_ui(f"✅ 成功获取 {len(venue_fields)} 个场地"))
                else:
                    self.after(0, lambda: self.log_to_ui(f"❌ 获取失败: HTTP {res.status_code}"))
            except Exception as e:
                self.after(0, lambda: self.log_to_ui(f"❌ 错误: {e}"))
            finally:
                if temp_bot: temp_bot.close_driver()

        threading.Thread(target=_fetch_fields, daemon=True).start()
        
    def _add_fields_to_ui(self, venue_fields):
        self.available_fields = {} # {Name: ID}
        
        if venue_fields and isinstance(venue_fields, list):
            # 1. 准备数据字典
            for field in venue_fields:
                self.available_fields[field['Name']] = field['Identity']
            
            # 2. 恢复已保存的选中项
            saved_fields_str = self.entry_fields.get("1.0", "end-1c").strip()
            saved_list = saved_fields_str.split(",") if saved_fields_str else []
            
            # 过滤
            self.selected_fields_data = [f for f in saved_list if f in self.available_fields]
            
            # 3. 更新按钮文字
            self.btn_select_fields.configure(text=f"已选 {len(self.selected_fields_data)} 个场地 ▼")
        else:
            self.btn_select_fields.configure(text="暂无场地数据")
    
    def _update_venue_options(self):
        """刷新场馆选择下拉列表"""
        venue_names = [v['Name'] for v in self.venue_data_cache] if self.venue_data_cache else ["请先更新场地信息"]
        
        # 更新下拉菜单选项
        self.opt_venue_select.configure(values=venue_names)
        if venue_names:
            # 如果配置里有旧值，且新列表里有，则保留；否则默认选中第一个
            current_selection = self.selected_venue_type.get()
            if current_selection not in venue_names:
                 self.selected_venue_type.set(venue_names[0])
            self.on_venue_selected(self.selected_venue_type.get())

    def update_venue_info(self):
        """从服务器抓取所有场地类型数据，并更新本地文件和 UI"""
        temp_acc = next((acc for acc in self.account_data_cache if acc.get('enabled', True)), None)
        if not temp_acc:
            self.log_to_ui("❌ 请先添加并启用至少一个账号，才能更新场地信息。")
            return
            
        def _fetch_and_update():
            # 这里的 BadmintonBot 也会根据 network_mode 自动处理
            global_cfg = self.get_config_data()
            temp_bot = BadmintonBot(temp_acc, global_cfg, LogManager(self.log_to_ui, "VenueFetch"))
            
            if not temp_bot.login(auto_close=False):
                self.log_to_ui("❌ 登录失败，无法更新场地信息。")
                return

            # 核心：将 UI 上的模式选择传入
            current_mode = self.network_mode_var.get()
            venue_types = fetch_all_venue_types(temp_bot.headers_gym, self.log_manager, current_mode)
            
            if venue_types:
                save_venue_data(self.base_path, venue_types)
                self.venue_data_cache = venue_types
                self.after(0, self._update_venue_options)
            
            temp_bot.close_driver()

        threading.Thread(target=_fetch_and_update, daemon=True).start()

    def on_venue_selected(self, venue_name):
        """当用户在下拉列表中选择了一个场馆后触发"""
        selected_venue = next((v for v in self.venue_data_cache if v['Name'] == venue_name), None)
        
        if selected_venue:
            # 设置 ID
            self.hidden_venue_id = selected_venue['Identity']
            
            # 更新时段 (本地)
            self._update_timeslot_selection(selected_venue)
            
            # 尝试从本地缓存加载具体场地
            cached_fields = selected_venue.get('SubFields', [])
            if cached_fields:
                self.log_to_ui(f"📂 已从本地加载 {len(cached_fields)} 个场地信息")
                self._add_fields_to_ui(cached_fields)
            else:
                # 如果没有缓存，清空数据，提示用户去联网获取
                self._clear_field_ui()
                # 【修改点】不再操作 collapse_fields，而是更新按钮提示
                if hasattr(self, 'btn_select_fields'):
                    self.btn_select_fields.configure(text="暂无数据 (请点击下方刷新) ▼")
        else:
            self._clear_timeslot_ui()
            self._clear_field_ui()

    def _manual_refresh_fields(self):
        """手动点击刷新按钮时触发"""
        current_venue_name = self.selected_venue_type.get()
        if not current_venue_name:
            self.log_to_ui("⚠️ 请先选择一个场馆")
            return

        selected_venue = next((v for v in self.venue_data_cache if v['Name'] == current_venue_name), None)
        
        if selected_venue:
            venue_id = selected_venue['Identity']
            self._update_field_selection(venue_id)
        else:
            self.log_to_ui("⚠️ 场馆数据无效")
            
    def create_input(self, parent, label, row, tag):
        lbl = ctk.CTkLabel(parent, text=label, font=ctk.CTkFont(size=13))
        lbl.grid(row=row, column=0, sticky="w", padx=20, pady=(5,0))
        setattr(self, f"lbl_{tag}", lbl)
        entry = ctk.CTkEntry(parent, corner_radius=10, height=35, border_width=1)
        entry.grid(row=row+1, column=0, padx=20, pady=(0, 10), sticky="ew")
        setattr(self, f"entry_{tag}", entry)

    def create_dual_input(self, parent, row, tag1, label1, tag2, label2):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=0, sticky="ew", padx=15, pady=5)
        frame.grid_columnconfigure(0, weight=1); frame.grid_columnconfigure(1, weight=1)
        
        f1 = ctk.CTkFrame(frame, fg_color="transparent")
        f1.grid(row=0, column=0, sticky="ew", padx=5)
        ctk.CTkLabel(f1, text=label1, font=ctk.CTkFont(size=11)).pack(anchor="w")
        e1 = ctk.CTkEntry(f1, corner_radius=10, height=30, border_width=1)
        e1.pack(fill="x")
        setattr(self, f"entry_{tag1}", e1)

        f2 = ctk.CTkFrame(frame, fg_color="transparent")
        f2.grid(row=0, column=1, sticky="ew", padx=5)
        ctk.CTkLabel(f2, text=label2, font=ctk.CTkFont(size=11)).pack(anchor="w")
        e2 = ctk.CTkEntry(f2, corner_radius=10, height=30, border_width=1)
        e2.pack(fill="x")
        setattr(self, f"entry_{tag2}", e2)

    def setup_main_area(self):
        self.main_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        self.main_frame.grid_rowconfigure(2, weight=1) 
        self.main_frame.grid_rowconfigure(3, weight=0) 
        self.main_frame.grid_columnconfigure(0, weight=1)

        # 1. 顶部
        self.top_bar = ctk.CTkFrame(self.main_frame, height=50, corner_radius=0)
        self.top_bar.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(self.top_bar, text="Badminton Pro", font=ctk.CTkFont(size=18, weight="bold")).pack(side="left", padx=20, pady=10)
        self.btn_action_container = ctk.CTkFrame(self.top_bar, fg_color="transparent")
        self.btn_action_container.pack(side="right", padx=20)
        self.btn_edit = ctk.CTkButton(self.btn_action_container, text="✏️ 编辑", width=80, command=self.start_edit_mode)
        self.btn_edit.pack(side="right")
        self.btn_save = ctk.CTkButton(self.btn_action_container, text="💾 完成", width=80, command=self.save_edit_changes)
        self.btn_save.pack(side="right", padx=5)
        self.btn_cancel = ctk.CTkButton(self.btn_action_container, text="✖ 取消", width=80, fg_color="gray", command=self.cancel_edit_changes)

        # 2. 标签页
        self.tab_view = ctk.CTkTabview(self.main_frame, corner_radius=10)
        self.tab_view.grid(row=1, column=0, sticky="nsew", padx=20, pady=(5, 10))
        self.tab_view.grid_rowconfigure(0, weight=1)
        
        # === Tab 1: 账号库 (保持不变) ===
        self.tab_acc = self.tab_view.add(" 👥 账号库 ")
        self.tab_acc.grid_columnconfigure(0, weight=1); self.tab_acc.grid_rowconfigure(2, weight=1)

        self.filter_frame = ctk.CTkFrame(self.tab_acc, height=40, fg_color="transparent")
        self.filter_frame.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        ctk.CTkLabel(self.filter_frame, text="排序:", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left", padx=(0,5))
        self.opt_sort = ctk.CTkOptionMenu(self.filter_frame, width=100, variable=self.sort_key, values=["默认排序", "运动时 ▼", "余额 ▼", "总资产 ▼"], command=lambda _: self.refresh_account_list_ui())
        self.opt_sort.pack(side="left", padx=5)
        ctk.CTkLabel(self.filter_frame, text="| 筛选:", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left", padx=(15,5))
        self.opt_filter_key = ctk.CTkOptionMenu(self.filter_frame, width=90, variable=self.filter_key, values=["无筛选", "运动时", "余额", "总资产"], command=lambda _: self.refresh_account_list_ui())
        self.opt_filter_key.pack(side="left", padx=5)
        self.opt_filter_op = ctk.CTkOptionMenu(self.filter_frame, width=70, variable=self.filter_op, values=[">=", "<="], command=lambda _: self.refresh_account_list_ui())
        self.opt_filter_op.pack(side="left", padx=5)
        self.entry_filter_val = ctk.CTkEntry(self.filter_frame, width=60, placeholder_text="值", textvariable=self.filter_val)
        self.entry_filter_val.pack(side="left", padx=5); self.entry_filter_val.bind("<Return>", lambda _: self.refresh_account_list_ui()) 
        ctk.CTkButton(self.filter_frame, text="🔍", width=40, command=self.refresh_account_list_ui).pack(side="left", padx=5)
        self.btn_toggle_all = ctk.CTkButton(self.filter_frame, text="✅ 全选可见", width=80, fg_color="#059669", hover_color="#047857", command=self.toggle_select_all_visible)
        self.btn_toggle_all.pack(side="right", padx=5)

        self.header_frame = ctk.CTkFrame(self.tab_acc, height=30, corner_radius=5)
        self.header_frame.grid(row=1, column=0, sticky="ew", pady=(0, 5))
        ctk.CTkLabel(self.header_frame, text="启用", width=40, font=ctk.CTkFont(size=11)).pack(side="left", padx=(10, 5))
        ctk.CTkLabel(self.header_frame, text="ID", width=30).pack(side="left")
        ctk.CTkLabel(self.header_frame, text="NetID", width=100, anchor="w").pack(side="left", padx=5)
        ctk.CTkLabel(self.header_frame, text="密码", width=60, anchor="w").pack(side="left", padx=5)
        ctk.CTkLabel(self.header_frame, text="🏸 运动时", width=70, anchor="center").pack(side="left", padx=5)
        ctk.CTkLabel(self.header_frame, text="💰 余额", width=70, anchor="center").pack(side="left", padx=5)

        self.scrollable_accounts = ctk.CTkScrollableFrame(self.tab_acc, corner_radius=10, label_text="")
        self.scrollable_accounts.grid(row=2, column=0, sticky="nsew")

        self.add_frame = ctk.CTkFrame(self.tab_acc, corner_radius=10)
        self.add_frame.grid(row=3, column=0, sticky="ew", pady=(10,0))
        self.new_netid = ctk.CTkEntry(self.add_frame, placeholder_text="NetID", width=120, border_width=1)
        self.new_netid.pack(side="left", padx=10, pady=10)
        self.new_pass = ctk.CTkEntry(self.add_frame, placeholder_text="Password", show="*", width=120, border_width=1)
        self.new_pass.pack(side="left", padx=10, pady=10)
        self.btn_add_acc = ctk.CTkButton(self.add_frame, text="+ 添加", width=80, command=self.add_account_to_ui)
        self.btn_add_acc.pack(side="left", padx=10)
        self.add_frame.grid_remove()

        # === Tab 2: 订单记录 (成功订单) ===
        self.tab_order = self.tab_view.add(" 📜 订单记录 ")
        self.tab_order.grid_columnconfigure(0, weight=1); self.tab_order.grid_rowconfigure(2, weight=1)
        
        self.order_tool_frame = ctk.CTkFrame(self.tab_order, height=35, fg_color="transparent")
        self.order_tool_frame.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        ctk.CTkLabel(self.order_tool_frame, text="成功订单列表", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=5)
        ctk.CTkButton(self.order_tool_frame, text="🧹 一键清理过期", height=24, fg_color="#64748b", hover_color="#475569", 
                      command=lambda: self.clean_expired_data("order")).pack(side="right", padx=5)
        ctk.CTkButton(self.order_tool_frame, text="☁️ 全量同步", height=24, fg_color="#3b82f6", hover_color="#2563eb", 
                      command=self.sync_cloud_orders).pack(side="right", padx=5)

        self.order_header = ctk.CTkFrame(self.tab_order, height=30, corner_radius=5)
        self.order_header.grid(row=1, column=0, sticky="ew", pady=(0, 5))
        ctk.CTkLabel(self.order_header, text="选择", width=30, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=(5, 5))
        ctk.CTkLabel(self.order_header, text="预定日期", width=90, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=5)
        ctk.CTkLabel(self.order_header, text="账号", width=80, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=5)
        ctk.CTkLabel(self.order_header, text="场地全称", width=140, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=5) # 调整宽度
        ctk.CTkLabel(self.order_header, text="时段", width=50, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=5)
        ctk.CTkLabel(self.order_header, text="操作", width=90, anchor="e", font=ctk.CTkFont(size=11)).pack(side="right", padx=10)
        
        self.scrollable_orders = ctk.CTkScrollableFrame(self.tab_order, corner_radius=10)
        self.scrollable_orders.grid(row=2, column=0, sticky="nsew")
        self.refresh_order_list_ui()

        # === Tab 3: 候补记录 (【新增】) ===
        self.tab_waitlist = self.tab_view.add(" ⏳ 候补记录 ")
        self.tab_waitlist.grid_columnconfigure(0, weight=1); self.tab_waitlist.grid_rowconfigure(2, weight=1)

        self.wait_tool_frame = ctk.CTkFrame(self.tab_waitlist, height=35, fg_color="transparent")
        self.wait_tool_frame.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        ctk.CTkLabel(self.wait_tool_frame, text="排队候补列表 (Pending)", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=5)
        ctk.CTkButton(self.wait_tool_frame, text="🧹 一键清理过期", height=24, fg_color="#64748b", hover_color="#475569", 
                      command=lambda: self.clean_expired_data("waitlist")).pack(side="right", padx=5)
        ctk.CTkButton(self.wait_tool_frame, text="☁️ 全量同步", height=24, fg_color="#3b82f6", hover_color="#2563eb", 
                      command=self.sync_cloud_orders).pack(side="right", padx=5)

        self.wait_header = ctk.CTkFrame(self.tab_waitlist, height=30, corner_radius=5)
        self.wait_header.grid(row=1, column=0, sticky="ew", pady=(0, 5))
        ctk.CTkLabel(self.wait_header, text="选择", width=30, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=(5, 5))
        ctk.CTkLabel(self.wait_header, text="预定日期", width=90, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=5)
        ctk.CTkLabel(self.wait_header, text="账号", width=80, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=5)
        ctk.CTkLabel(self.wait_header, text="候补内容", width=140, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=5)
        ctk.CTkLabel(self.wait_header, text="时段", width=50, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left", padx=5)
        ctk.CTkLabel(self.wait_header, text="操作", width=90, anchor="e", font=ctk.CTkFont(size=11)).pack(side="right", padx=10)

        self.scrollable_waitlist = ctk.CTkScrollableFrame(self.tab_waitlist, corner_radius=10)
        self.scrollable_waitlist.grid(row=2, column=0, sticky="nsew")
        self.refresh_waitlist_ui() # 【新增】刷新候补列表

        # 3. 日志 (保持不变)
        self.log_container = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.log_container.grid(row=2, column=0, sticky="nsew", padx=20, pady=(0, 20))
        self.log_container.grid_rowconfigure(1, weight=1); self.log_container.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self.log_container, text="运行日志", font=ctk.CTkFont(size=14, weight="bold")).grid(row=0, column=0, sticky="w", pady=(5,5))
        self.log_box = ctk.CTkTextbox(self.log_container, height=120, corner_radius=15, font=("Consolas", 12), border_width=1)
        self.log_box.grid(row=1, column=0, sticky="nsew")
        self.log_box.configure(state="disabled")

        # 4. 底部控制区 (保持不变)
        self.action_frame = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.action_frame.grid(row=3, column=0, sticky="ew", padx=15, pady=(0, 20))
        
        self.action_frame.grid_columnconfigure(0, weight=1)
        self.action_frame.grid_columnconfigure(1, weight=1)
        self.action_frame.grid_columnconfigure(2, weight=1)

        btn_params = {"height": 45, "corner_radius": 12, "font": ctk.CTkFont(size=15, weight="bold")}
        
        # Row 1
        self.btn_start = ctk.CTkButton(self.action_frame, text="🚀 启动任务", command=self.start_tasks, **btn_params)
        self.btn_start.grid(row=0, column=0, sticky="ew", padx=3, pady=3)
        self.btn_stop = ctk.CTkButton(self.action_frame, text="⏹ 停止任务", fg_color="#C42B1C", state="disabled", command=self.stop_tasks, **btn_params)
        self.btn_stop.grid(row=0, column=1, sticky="ew", padx=3, pady=3)
        self.btn_batch_cancel = ctk.CTkButton(self.action_frame, text="批量退订/取消候补", fg_color="#ef4444", 
                                      command=self.batch_cancel_tasks, state="disabled", **btn_params) 
        self.btn_batch_cancel.grid(row=0, column=2, sticky="ew", padx=3, pady=3)

        # Row 2
        self.btn_sync = ctk.CTkButton(self.action_frame, text="⏱️ 校准时间", command=self.sync_server_time, **btn_params)
        self.btn_sync.grid(row=1, column=0, sticky="ew", padx=3, pady=3)
        self.btn_calib = ctk.CTkButton(self.action_frame, text="🧪 测速校准", fg_color="#ea580c", hover_color="#c2410c", command=self.run_calibration, **btn_params)
        self.btn_calib.grid(row=1, column=1, sticky="ew", padx=3, pady=3)
        self.btn_query = ctk.CTkButton(self.action_frame, text="💰 查余额", fg_color="#8b5cf6", hover_color="#7c3aed", command=self.check_all_balances, **btn_params)
        self.btn_query.grid(row=1, column=2, sticky="ew", padx=3, pady=3)

    def refresh_waitlist_ui(self):
        """刷新候补列表 UI"""
        for widget in self.scrollable_waitlist.winfo_children(): widget.destroy()
        current_theme = self.theme_menu.get()
        theme_colors = COLOR_THEMES.get(current_theme, COLOR_THEMES[DEFAULT_THEME_KEY])
        
        self.selected_waitlist_indices.clear() 
        self.waitlist_checkbox_vars.clear()

        if not self.waitlist_data_cache:
            ctk.CTkLabel(self.scrollable_waitlist, text="暂无候补记录", text_color="gray").pack(pady=20)
            return

        for idx, item in enumerate(self.waitlist_data_cache):
            def toggle_w_selection(index, var):
                if var.get(): self.selected_waitlist_indices.add(index)
                else: self.selected_waitlist_indices.discard(index)
                self._update_batch_cancel_button() # 更新按钮状态

            row = ctk.CTkFrame(self.scrollable_waitlist, corner_radius=5, fg_color=theme_colors["input"], height=35)
            row.pack(fill="x", pady=2, padx=2)
            
            cb_var = ctk.BooleanVar(value=False)
            cb = ctk.CTkCheckBox(row, text="", variable=cb_var, command=lambda i=idx, v=cb_var: toggle_w_selection(i, v))
            cb.pack(side="left", padx=5)
            self.waitlist_checkbox_vars.append(cb_var)
            
            display_date = item.get('order_date', item.get('date', '')) 
            ctk.CTkLabel(row, text=display_date, width=90, anchor="w", font=ctk.CTkFont(size=12)).pack(side="left", padx=(10, 5))
            ctk.CTkLabel(row, text=item.get('netid', ''), width=80, anchor="w", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=5)
            # 候补一般没有具体场地，显示 Description
            venue_display = item.get('full_venue', '候补队列')
            ctk.CTkLabel(row, text=venue_display, width=140, anchor="w", text_color="#f59e0b").pack(side="left", padx=5)
            ctk.CTkLabel(row, text=item.get('time', ''), width=50, anchor="w").pack(side="left", padx=5)
            
            action_box = ctk.CTkFrame(row, fg_color="transparent")
            action_box.pack(side="right", padx=5)

            # 取消候补
            ctk.CTkButton(action_box, text="取消", width=40, height=24, fg_color="#ef4444", hover_color="#dc2626", 
                          command=lambda i=idx: self.trigger_cancel_waitlist(i)).pack(side="left", padx=2)
            # 删除记录
            ctk.CTkButton(action_box, text="❌", width=30, height=24, fg_color="#64748b", hover_color="#475569",
                          command=lambda i=idx: self.delete_local_record(i, "waitlist")).pack(side="left", padx=2)
            

    def sync_cloud_orders(self):
        """同步云端订单和候补信息"""
        if not self.account_data_cache: self.log_to_ui("⚠️ 无账号"); return
        enabled_accounts = [acc for acc in self.account_data_cache if acc.get('enabled', True)]
        if not enabled_accounts: self.log_to_ui("⚠️ 请先在账号库中勾选需要同步的账号"); return

        self.log_manager = LogManager(self.log_to_ui, "Sync")
        current_cfg = self.get_config_data()
        self.log_manager.log_system(f"☁️ 开始全量同步 {len(enabled_accounts)} 个账号...")

        try: limit_val = int(current_cfg.get('browser_limit', 5))
        except: limit_val = 5
        sync_semaphore = threading.Semaphore(limit_val)
        
        self.executor = ThreadPoolExecutor(max_workers=len(enabled_accounts))
        futures = []
        
        lock = threading.Lock()
        fetched_orders_map = {}   # {netid: [orders...]}
        fetched_waitlist_map = {} # {netid: [waitlist_items...]}

        def _fetch_worker(acc):
            netid = acc['netid']
            bot = BadmintonBot(acc, current_cfg, self.log_manager, login_semaphore=sync_semaphore)
            if bot.login(auto_close=False):
                # 1. 获取成功订单 (waitingList=false)
                raw_orders = bot.get_my_bookings(is_waitlist=False)
                # 2. 获取候补列表 (waitingList=true)
                raw_waitlist = bot.get_my_bookings(is_waitlist=True)
                
                bot.close_driver()
                
                # --- 处理成功订单 ---
                valid_orders = []
                for b in raw_orders:
                    if b.get('Status') != 'Accepted': continue
                    dt_str = b.get('StartDateTime')
                    try:
                        dt_cst = dateutil.parser.isoparse(dt_str).astimezone(timezone(timedelta(hours=8)))
                    except: continue
                    
                    # 订单使用 VenueName 显示全称
                    full_name = b.get('VenueName', '')
                    valid_orders.append({
                        "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "netid": netid,
                        "venue": full_name.split("-")[-1] if "-" in full_name else full_name, # 简写
                        "time": dt_cst.strftime("%H:%M"),
                        "full_venue": full_name, # 全称
                        "order_date": dt_cst.strftime("%Y-%m-%d")
                    })
                
                # --- 处理候补列表 ---
                valid_waitlist = []
                for b in raw_waitlist:
                    # 状态通常是 Pending 或 WaitingList
                    if b.get('Status') not in ['Pending', 'WaitingList']: continue
                    dt_str = b.get('StartDateTime')
                    try:
                        dt_cst = dateutil.parser.isoparse(dt_str).astimezone(timezone(timedelta(hours=8)))
                    except: continue

                    # 候补使用 Description 显示全称 (VenueName通常为null)
                    desc = b.get('Description', '')
                    valid_waitlist.append({
                        "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "netid": netid,
                        "venue": "候补", 
                        "time": dt_cst.strftime("%H:%M"),
                        "full_venue": desc + " (候补)", # 加上后缀区分
                        "order_date": dt_cst.strftime("%Y-%m-%d")
                    })

                with lock:
                    fetched_orders_map[netid] = valid_orders
                    fetched_waitlist_map[netid] = valid_waitlist
                
                self.log_manager.log(netid, f"同步: {len(valid_orders)}订单, {len(valid_waitlist)}候补")
            else:
                self.log_manager.log(netid, "登录失败，跳过同步")

        for acc in enabled_accounts:
            f = self.executor.submit(_fetch_worker, acc)
            futures.append(f)

        def _finish_sync():
            from concurrent.futures import wait
            wait(futures)
            
            synced_netids = set(fetched_orders_map.keys()) | set(fetched_waitlist_map.keys())
            
            # --- 更新订单缓存 ---
            new_orders = [o for o in self.orders_data_cache if o.get('netid') not in synced_netids]
            for netid, items in fetched_orders_map.items(): new_orders.extend(items)
            new_orders.sort(key=lambda x: x.get('order_date', ''), reverse=True)
            self.orders_data_cache = new_orders
            
            # --- 更新候补缓存 ---
            new_waitlist = [o for o in self.waitlist_data_cache if o.get('netid') not in synced_netids]
            for netid, items in fetched_waitlist_map.items(): new_waitlist.extend(items)
            new_waitlist.sort(key=lambda x: x.get('order_date', ''), reverse=True)
            self.waitlist_data_cache = new_waitlist
            
            # 保存文件
            self.save_json_data(self.orders_file, self.orders_data_cache)
            self.save_json_data(self.waitlist_file, self.waitlist_data_cache)
            
            self.after(0, self.refresh_order_list_ui)
            self.after(0, self.refresh_waitlist_ui)
            self.log_manager.log_system("✅ 全量同步完成")

        threading.Thread(target=_finish_sync, daemon=True).start()

    def save_json_data(self, filepath, data):
        try:
            with open(filepath, "w", encoding='utf-8') as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
        except: pass

    def clean_expired_data(self, dtype="order"):
        """清理过期数据 (order 或 waitlist)"""
        today_str = datetime.now().strftime("%Y-%m-%d")
        target_cache = self.orders_data_cache if dtype == "order" else self.waitlist_data_cache
        file_path = self.orders_file if dtype == "order" else self.waitlist_file
        
        new_list = []
        removed_count = 0
        for item in target_cache:
            o_date = item.get('order_date', item.get('date', '')[:10])
            if o_date >= today_str:
                new_list.append(item)
            else:
                removed_count += 1
        
        if dtype == "order": self.orders_data_cache = new_list
        else: self.waitlist_data_cache = new_list
        
        self.save_json_data(file_path, new_list)
        
        if dtype == "order": self.refresh_order_list_ui()
        else: self.refresh_waitlist_ui()
        
        self.log_to_ui(f"🧹 已清理 {removed_count} 条过期{'订单' if dtype=='order' else '候补'}")

    def delete_local_record(self, index, dtype="order"):
        """手动删除单条记录"""
        target_cache = self.orders_data_cache if dtype == "order" else self.waitlist_data_cache
        file_path = self.orders_file if dtype == "order" else self.waitlist_file
        
        if 0 <= index < len(target_cache):
            del target_cache[index]
            self.save_json_data(file_path, target_cache)
            
            if dtype == "order": self.refresh_order_list_ui()
            else: self.refresh_waitlist_ui()

    def _update_batch_cancel_button(self):
        """同时检查订单和候补的选中情况"""
        total_selected = len(self.selected_order_indices) + len(self.selected_waitlist_indices)
        if total_selected > 0:
            self.btn_batch_cancel.configure(state="normal")
        else:
            self.btn_batch_cancel.configure(state="disabled")

    def batch_cancel_tasks(self):
        """批量退订/取消候补"""
        total_sel = len(self.selected_order_indices) + len(self.selected_waitlist_indices)
        if total_sel == 0: return

        # 收集所有需要处理的项目，带上类型标记
        tasks_map = {} # {netid: [{'item': item, 'dtype': 'order'/'waitlist'}, ...]}
        
        # 收集订单
        for idx in self.selected_order_indices:
            item = self.orders_data_cache[idx]
            netid = item.get('netid')
            if netid not in tasks_map: tasks_map[netid] = []
            tasks_map[netid].append({'item': item, 'dtype': 'order'})
            
        # 收集候补
        for idx in self.selected_waitlist_indices:
            item = self.waitlist_data_cache[idx]
            netid = item.get('netid')
            if netid not in tasks_map: tasks_map[netid] = []
            tasks_map[netid].append({'item': item, 'dtype': 'waitlist'})

        self.log_manager = LogManager(self.log_to_ui, "BatchCancel")
        self.log_manager.log_system(f"🗑️ 启动批量处理: {total_sel} 项任务...")
        
        self.btn_batch_cancel.configure(state="disabled", text="正在处理...")
        
        try: limit_val = int(self.entry_browser_limit.get())
        except: limit_val = 5
        cancel_semaphore = threading.Semaphore(limit_val)

        self.executor = ThreadPoolExecutor(max_workers=len(tasks_map))
        futures = []
        
        # 成功列表: "dtype|netid|date|time|venue"
        success_sigs = []
        sig_lock = threading.Lock()

        for netid, tasks in tasks_map.items():
            account = next((acc for acc in self.account_data_cache if acc['netid'] == netid), None)
            if account:
                f = self.executor.submit(self._batch_cancel_worker, account, tasks, cancel_semaphore, success_sigs, sig_lock)
                futures.append(f)

        threading.Thread(target=self._monitor_batch_finish, args=(futures, success_sigs), daemon=True).start()

    def _batch_cancel_worker(self, account, tasks, semaphore, success_sigs, lock):
        netid = account['netid']
        bot = BadmintonBot(account, self.get_config_data(), LogManager(self.log_to_ui, f"Cancel_{netid}"), login_semaphore=semaphore)
        try:
            for task in tasks:
                item = task['item']
                dtype = task['dtype']
                # 处理名称后缀
                f_venue = item.get('full_venue')
                if dtype == 'waitlist': f_venue = f_venue.replace(" (候补)", "")
                
                success, msg = bot.smart_cancel(f_venue, item.get('order_date'), item.get('time'))
                if success:
                    # 生成唯一特征
                    sig = f"{dtype}|{netid}|{item.get('order_date')}|{item.get('time')}|{item.get('full_venue')}"
                    with lock: success_sigs.append(sig)
                else:
                    self.log_to_ui(f"❌ {netid} 失败: {msg}")
        except Exception as e:
            self.log_to_ui(f"❌ {netid} 异常: {e}")
        finally:
            bot.close_driver()

    def _monitor_batch_finish(self, futures, success_sigs):
        from concurrent.futures import wait
        wait(futures)
        
        def _cleanup():
            # 清理订单
            new_orders = []
            for item in self.orders_data_cache:
                sig = f"order|{item.get('netid')}|{item.get('order_date')}|{item.get('time')}|{item.get('full_venue')}"
                if sig not in success_sigs: new_orders.append(item)
            self.orders_data_cache = new_orders
            
            # 清理候补
            new_wait = []
            for item in self.waitlist_data_cache:
                sig = f"waitlist|{item.get('netid')}|{item.get('order_date')}|{item.get('time')}|{item.get('full_venue')}"
                if sig not in success_sigs: new_wait.append(item)
            self.waitlist_data_cache = new_wait
            
            self.save_json_data(self.orders_file, self.orders_data_cache)
            self.save_json_data(self.waitlist_file, self.waitlist_data_cache)
            self.refresh_order_list_ui()
            self.refresh_waitlist_ui()
            
            self.btn_batch_cancel.configure(state="normal", text="批量退订/取消候补")
            self.log_manager.log_system(f"🎉 批量处理结束")

        self.after(0, _cleanup)
        
    def _cancel_single_account_orders(self, account, orders, semaphore, success_sigs, lock):
        """单个账号批量退订"""
        netid = account['netid']
        temp_bot = BadmintonBot(account, self.get_config_data(), LogManager(self.log_to_ui, f"Cancel_{netid}"), login_semaphore=semaphore)
        
        try:
            for order in orders:
                success, msg = temp_bot.smart_cancel(order['full_venue'], order['order_date'], order['time'])
                if success:
                    # 生成唯一特征：netid|order_date|time|full_venue
                    sig = f"{netid}|{order.get('order_date')}|{order.get('time')}|{order.get('full_venue')}"
                    with lock:
                        success_sigs.append(sig)
                else:
                    self.log_to_ui(f"❌ {netid} 退订失败: {msg}")
        except Exception as e:
            self.log_to_ui(f"❌ {netid} 异常: {e}")
        finally:
            temp_bot.close_driver()

    def _monitor_batch_cancel_completion(self, futures, success_sigs):
        from concurrent.futures import wait
        wait(futures)
        
        # 主线程统一执行删除操作
        def _cleanup_local_data():
            # 过滤掉已成功的订单
            # 如果订单的特征在 success_sigs 里，就不要它了
            new_cache = []
            removed_count = 0
            for order in self.orders_data_cache:
                sig = f"{order.get('netid')}|{order.get('order_date')}|{order.get('time')}|{order.get('full_venue')}"
                if sig in success_sigs:
                    removed_count += 1
                else:
                    new_cache.append(order)
            
            self.orders_data_cache = new_cache
            try:
                with open(self.orders_file, "w", encoding='utf-8') as f:
                    json.dump(self.orders_data_cache, f, indent=4, ensure_ascii=False)
            except: pass
            
            self.refresh_order_list_ui()
            self.btn_batch_cancel.configure(state="normal", text="批量退订")
            self.log_manager.log_system(f"🎉 批量退订完成，本地移除 {removed_count} 条记录。")

        self.after(0, _cleanup_local_data)
        
    def _cancel_single_account_orders(self, account, grouped_orders):
        """单个账号线程：串行处理其所有选中订单 (保持 Session 复用)"""
        netid = account['netid']
        # 初始化 Bot，注意：这里不需要 config，给空字典即可
        temp_bot = BadmintonBot(account, self.get_config_data(), LogManager(self.log_to_ui, f"Cancel_{netid}"))
        
        # 倒序处理，避免删除后索引错乱
        grouped_orders.sort(key=lambda x: x['index'], reverse=True) 
        
        try:
            for item in grouped_orders:
                order = item['order']
                order_index = item['index']
                
                # 调用智能退订
                # 由于我们修改了 smart_cancel，第一次循环会自动登录
                # 第二次循环会复用 Authorization，不会重复登录
                success, msg = temp_bot.smart_cancel(order['full_venue'], order['order_date'], order['time'])
                
                if success:
                    # 使用 after 确保 UI 操作在主线程安全执行
                    # 【修复】：传入 order 对象而不是 index
                    self.after(0, lambda: self.remove_specific_order(order))
                else:
                    self.log_to_ui(f"❌ {netid} 退订 {order['venue']} 失败: {msg}")
                    
        except Exception as e:
            self.log_to_ui(f"❌ {netid} 批量退订过程出错: {e}")
        finally:
            # 【关键修改】：所有订单处理完（或出错）后，统一关闭浏览器
            temp_bot.close_driver()
            temp_bot.log_system(f"✅ 账号 {netid} 的批量退订任务处理完毕，浏览器已关闭。")


    def _monitor_batch_cancel_completion(self, futures):
        """等待所有批量退订线程完成，并复位 UI"""
        from concurrent.futures import wait
        
        wait(futures)
        
        # 所有任务完成后，复位 UI 按钮
        self.after(0, lambda: self.btn_batch_cancel.configure(state="normal", text="批量退订"))
        self.log_manager.log_system("🎉 所有批量退订任务已完成。")
            
    def refresh_order_list_ui(self):
        for widget in self.scrollable_orders.winfo_children(): widget.destroy()
        current_theme = self.theme_menu.get()
        theme_colors = COLOR_THEMES.get(current_theme, COLOR_THEMES[DEFAULT_THEME_KEY])
        
        self.selected_order_indices.clear() 
        self.order_checkbox_vars.clear()

        if not self.orders_data_cache:
            ctk.CTkLabel(self.scrollable_orders, text="暂无成功订单", text_color="gray").pack(pady=20)
            return

        for idx, order in enumerate(self.orders_data_cache):
            def toggle_selection(index, var):
                if var.get(): self.selected_order_indices.add(index)
                else: self.selected_order_indices.discard(index)
                self._update_batch_cancel_button()

            row = ctk.CTkFrame(self.scrollable_orders, corner_radius=5, fg_color=theme_colors["input"], height=35)
            row.pack(fill="x", pady=2, padx=2)
            
            cb_var = ctk.BooleanVar(value=False)
            cb = ctk.CTkCheckBox(row, text="", variable=cb_var, command=lambda i=idx, v=cb_var: toggle_selection(i, v))
            cb.pack(side="left", padx=5)
            self.order_checkbox_vars.append(cb_var)
            
            display_date = order.get('order_date', order.get('date', '')) 
            ctk.CTkLabel(row, text=display_date, width=90, anchor="w", font=ctk.CTkFont(size=12)).pack(side="left", padx=(10, 5))
            ctk.CTkLabel(row, text=order.get('netid', ''), width=80, anchor="w", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=5)
            # 显示全称
            venue_display = order.get('full_venue', order.get('venue', ''))
            ctk.CTkLabel(row, text=venue_display, width=140, anchor="w", text_color="#10b981").pack(side="left", padx=5)
            ctk.CTkLabel(row, text=order.get('time', ''), width=50, anchor="w").pack(side="left", padx=5)
            
            action_box = ctk.CTkFrame(row, fg_color="transparent")
            action_box.pack(side="right", padx=5)

            ctk.CTkButton(action_box, text="退订", width=40, height=24, fg_color="#ef4444", hover_color="#dc2626", 
                                     command=lambda i=idx: self.trigger_cancel(i)).pack(side="left", padx=2)
            
            ctk.CTkButton(action_box, text="❌", width=30, height=24, fg_color="#64748b", hover_color="#475569",
                          command=lambda i=idx: self.delete_local_record(i, "order")).pack(side="left", padx=2)

    def clean_expired_orders(self):
        """清理已过期的订单（预定日期 < 今天）"""
        today_str = datetime.now().strftime("%Y-%m-%d")
        new_list = []
        removed_count = 0
        
        for order in self.orders_data_cache:
            # 优先使用 order_date (例如 "2025-12-22")
            o_date = order.get('order_date')
            if not o_date:
                # 兼容旧数据，截取 date 字段的前10位
                o_date = order.get('date', '')[:10]
            
            # 如果订单日期 >= 今天，保留；否则删除
            if o_date >= today_str:
                new_list.append(order)
            else:
                removed_count += 1
                
        self.orders_data_cache = new_list
        try:
            with open(self.orders_file, "w", encoding='utf-8') as f:
                json.dump(self.orders_data_cache, f, indent=4, ensure_ascii=False)
        except: pass
        
        self.refresh_order_list_ui()
        self.log_to_ui(f"🧹 已清理 {removed_count} 条过期订单")

    def delete_local_order_record(self, index):
        """手动删除单条订单记录（仅本地删除，不退订）"""
        if 0 <= index < len(self.orders_data_cache):
            del self.orders_data_cache[index]
            try:
                with open(self.orders_file, "w", encoding='utf-8') as f:
                    json.dump(self.orders_data_cache, f, indent=4, ensure_ascii=False)
            except: pass
            self.refresh_order_list_ui()
            
    def trigger_cancel_waitlist(self, index):
        """单个取消候补"""
        item = self.waitlist_data_cache[index]
        self._generic_cancel_trigger(item, index, "waitlist")
        
    def trigger_cancel(self, index):
        """单个退订"""
        item = self.orders_data_cache[index]
        self._generic_cancel_trigger(item, index, "order")

    def _generic_cancel_trigger(self, item, index, dtype):
        """通用的取消触发逻辑 (修正网络模式BUG版)"""
        netid = item.get('netid')
        full_venue = item.get('full_venue')
        
        # 修正：如果是候补，去掉我们在同步时添加的 "(候补)" 后缀，以便 smart_cancel 匹配
        if dtype == "waitlist" and full_venue:
            full_venue = full_venue.replace(" (候补)", "")
            
        order_date = item.get('order_date')
        time_slot = item.get('time')

        account = next((acc for acc in self.account_data_cache if acc['netid'] == netid), None)
        if not account:
            self.log_to_ui(f"❌ 找不到账号 {netid}")
            return

        def _cancel_thread():
            self.log_to_ui(f"⏳ 正在云端取消: {netid} - {full_venue}...")
            
            # 【核心修复】这里必须传入 self.get_config_data() 
            # 否则 Bot 无法读取到界面上设置的 "network_mode" (校外模式)，
            # 就会默认去连校内网，导致校外退订失败。
            current_config = self.get_config_data()
            
            temp_bot = BadmintonBot(account, current_config, LogManager(self.log_to_ui, "Cancel"))
            
            # 调用 smart_cancel
            success, msg = temp_bot.smart_cancel(full_venue, order_date, time_slot)
            
            if success:
                # 成功后在主线程更新UI
                self.after(0, lambda: self.delete_local_record(index, dtype))
                temp_bot.close_driver()
            else:
                self.log_to_ui(f"❌ 取消失败: {msg}")
                temp_bot.close_driver()
                
        threading.Thread(target=_cancel_thread, daemon=True).start()

    def remove_order_from_list(self, index):
        """退订成功后从列表删除"""
        if 0 <= index < len(self.orders_data_cache):
            del self.orders_data_cache[index]
            # 更新本地文件
            try:
                with open(self.orders_file, "w", encoding='utf-8') as f:
                    json.dump(self.orders_data_cache, f, indent=4, ensure_ascii=False)
            except: pass
            self.refresh_order_list_ui()
            self.log_to_ui("✅ 订单已从列表移除")

    def remove_specific_order(self, order_obj):
        """根据对象引用移除订单 (修复批量退订时的索引错位bug)"""
        # 核心修复：直接在列表中查找该对象并移除，不依赖不可靠的索引
        if order_obj in self.orders_data_cache:
            self.orders_data_cache.remove(order_obj)
            # 更新本地文件
            try:
                with open(self.orders_file, "w", encoding='utf-8') as f:
                    json.dump(self.orders_data_cache, f, indent=4, ensure_ascii=False)
            except: pass
            self.refresh_order_list_ui()
            self.log_to_ui("✅ 订单已从列表移除")
        else:
            self.log_to_ui("⚠️ 尝试移除订单，但列表中未找到 (可能已被移除)")
    
    def start_tasks(self):
        self.sync_server_time()
        if not self.account_data_cache: self.log_to_ui("⚠️ 请先添加账号"); return
        enabled_accounts = [acc for acc in self.account_data_cache if acc.get('enabled', True)]
        if not enabled_accounts: self.log_to_ui("⚠️ 没有启用的账号"); return
        
        self.save_config()
        global_cfg = self.get_config_data()
        
        if not global_cfg['times']: self.log_to_ui("🛑 错误：未选择任何目标时段！"); return

        if self.is_editing: self.save_edit_changes()
        
        self.log_manager = LogManager(self.log_to_ui, "Task")
        self.log_box.configure(state="normal"); self.log_box.delete("1.0", "end"); self.log_box.configure(state="disabled")
        
        self.log_manager.log_system(f"🚀 启动任务 ({len(enabled_accounts)}个账号)")
        self.btn_start.configure(state="disabled"); self.btn_stop.configure(state="normal")

        self.shared_hourly_counts = {}
        self.shared_in_flight = {}
        self.shared_lock = threading.Lock()
        
        # 【修改】从配置读取并发限制
        try:
            limit_val = int(global_cfg.get('browser_limit', 5))
        except: limit_val = 5
        self.login_semaphore = threading.Semaphore(limit_val) 
        self.log_to_ui(f"⚙️ 浏览器并发限制: {limit_val}")

        def on_order_success(netid, venue, time_slot, full_venue, order_date): 
            self.save_new_order(netid, venue, time_slot, full_venue, order_date)
        def on_mission_finish(): self.after(0, lambda: self._handle_all_complete())

        self.bots = []
        self.executor = ThreadPoolExecutor(max_workers=len(enabled_accounts))
        self.futures = []

        for i, acc in enumerate(enabled_accounts):
            bot = BadmintonBot(acc, global_cfg, self.log_manager, index=i, 
                               shared_counts=self.shared_hourly_counts, 
                               shared_in_flight=self.shared_in_flight,
                               shared_lock=self.shared_lock,
                               success_callback=on_order_success,
                               completion_callback=on_mission_finish,
                               login_semaphore=self.login_semaphore)
            self.bots.append(bot)
            future = self.executor.submit(bot.run) 
            self.futures.append(future)

        threading.Thread(target=self._monitor_threads, daemon=True).start()

    def _monitor_threads(self):
        """幕后监工：阻塞等待所有线程结束"""
        from concurrent.futures import wait
        
        # 这行代码会一直卡住，直到所有账号线程都结束（无论成功失败）
        wait(self.futures)
        
        # 所有人都完事了，通知主界面复位
        self.after(0, self._handle_all_threads_done)

    def _handle_all_threads_done(self):
        """所有线程结束后的收尾工作"""
        # 如果按钮已经是"启动"状态（说明是用户手动点的停止，或者是全局上限触发的停止），就不多此一举了
        if self.btn_start.cget("state") == "normal":
            return
            
        self.log_to_ui("🏁 所有账号任务均已结束 (单号上限或异常退出)。")
        self.stop_tasks()

    # === 新增：处理全部完成的辅助函数 ===
    def _handle_all_complete(self):
        # 检查是否已经停止了（防止多个线程重复触发）
        if self.btn_start.cget("state") == "normal": 
            return
        
        self.log_to_ui("🎉🎉🎉 所有设定时段均已抢满！系统自动停止。")
        self.stop_tasks()

    def stop_tasks(self):
        for bot in self.bots: bot.stop_flag = True
        if self.executor: self.executor.shutdown(wait=False)
        self.btn_start.configure(state="normal"); self.btn_stop.configure(state="disabled")
        if hasattr(self, 'log_manager'): self.log_manager.log_system("🛑 停止指令")

    def check_all_balances(self):
        if not self.account_data_cache: self.log_to_ui("⚠️ 无账号"); return
        enabled_accounts = [acc for acc in self.account_data_cache if acc.get('enabled', True)]
        if not enabled_accounts: self.log_to_ui("⚠️ 无启用账号"); return

        self.log_manager = LogManager(self.log_to_ui, "Balance")
        self.log_box.configure(state="normal"); self.log_box.delete("1.0", "end"); self.log_box.configure(state="disabled")
        
        current_cfg = self.get_config_data()
        self.log_manager.log_system(f"🔍 查询余额 ({len(enabled_accounts)}个) [{current_cfg['network_mode']}]...")
        self.btn_query.configure(state="disabled")

        # 【修改】从配置读取并发限制
        try: limit_val = int(current_cfg.get('browser_limit', 5))
        except: limit_val = 5
        balance_semaphore = threading.Semaphore(limit_val)

        self.executor = ThreadPoolExecutor(max_workers=len(enabled_accounts))
        futures = []
        
        def create_callback(target_acc):
            def on_data_received(credits, cash):
                target_acc['credits'] = credits; target_acc['cash'] = cash
                self.after(0, self.save_config); self.after(0, self.refresh_account_list_ui)
            return on_data_received

        for acc in enabled_accounts:
            bot = BadmintonBot(acc, current_cfg, self.log_manager, login_semaphore=balance_semaphore)
            f = self.executor.submit(bot.get_balance, create_callback(acc))
            futures.append(f)

        def _wait_and_restore():
            from concurrent.futures import wait
            wait(futures)
            self.after(0, lambda: self.btn_query.configure(state="normal"))
            self.log_manager.log_system("✅ 所有余额查询已完成")

        threading.Thread(target=_wait_and_restore, daemon=True).start()


    def log_to_ui(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"{datetime.now().strftime('%H:%M:%S')} {msg}\n")
        self.log_box.see("end"); self.log_box.configure(state="disabled")

    def get_config_data(self):
        """获取当前UI配置"""
        selected_times = self.selected_times_data
        if not selected_times:
            raw_times = self.entry_time.get()
            if raw_times: selected_times = raw_times.replace("，", ",").split(",")

        selected_fields = self.selected_fields_data
        if not selected_fields:
             raw_fields = self.entry_fields.get("1.0", "end-1c").strip()
             if raw_fields: selected_fields = raw_fields.replace("，", ",").split(",")

        selected_venue_name = self.selected_venue_type.get()
        venue_obj = next((v for v in self.venue_data_cache if v.get('Name') == selected_venue_name), None)
        venue_id = venue_obj.get('Identity') if venue_obj else self.hidden_venue_id
        if not venue_id: venue_id = DEFAULT_CONFIG["venue_id"]

        # 【安全获取】浏览器并发限制
        b_limit = "5"
        if hasattr(self, 'entry_browser_limit'):
            val = self.entry_browser_limit.get()
            if val.strip(): b_limit = val
            
        # 【新增】获取候补延迟
        w_delay = "3.0"
        if hasattr(self, 'entry_wait_delay'):
            w_delay = self.entry_wait_delay.get()

        return {
            "date": self.entry_date.get(), 
            "times": selected_times, 
            "venue_id": venue_id, 
            "fields": selected_fields, 
            "target_time": self.entry_target.get(),
            "target_count": self.entry_count.get(),
            "global_limit": self.entry_global_limit.get(),
            "min_cost": self.entry_cost.get(),
            "login_retries": self.entry_login_retries.get(),
            "pre_fire_ms": self.entry_pre_fire_ms.get(),
            "interval_ms": self.entry_interval_ms.get(),
            "mode": self.mode_var.get(), 
            "theme": self.theme_menu.get(),
            "enable_ntp": self.ntp_var.get(),
            "accounts": self.account_data_cache,
            "network_mode": self.network_mode_var.get(),
            "auto_wait": self.auto_wait_var.get(),
            "auto_wait_delay": w_delay, # 新增
            "browser_limit": b_limit
        }

    def apply_custom_theme(self, theme_name):
        colors = COLOR_THEMES.get(theme_name, COLOR_THEMES[DEFAULT_THEME_KEY])
        self.configure(fg_color=colors["main"])
        self.sidebar.configure(fg_color=colors["sidebar"])
        self.top_bar.configure(fg_color=colors["sidebar"])
        btns = [self.btn_edit, self.btn_start, self.btn_add_acc, self.btn_save, self.btn_query]
        for btn in btns:
            if btn == self.btn_save: btn.configure(fg_color="green", hover_color="darkgreen")
            else: btn.configure(fg_color=colors["btn"], hover_color=colors["hover"])
        self.btn_sync.configure(fg_color=colors.get("neutral", "gray"), hover_color=colors.get("neutral_hover", "darkgray"))
        self.theme_menu.configure(fg_color=colors["btn"], button_color=colors["btn"], button_hover_color=colors["hover"])
        for rb in [self.rb_direct, self.rb_schedule]: rb.configure(fg_color=colors["btn"], hover_color=colors["hover"])
        
        self.scrollable_accounts.configure(fg_color=colors["card"])
        self.scrollable_orders.configure(fg_color=colors["card"])
        self.add_frame.configure(fg_color=colors["card"])
        
        # 【修改】将 entry_wait_delay 加入到颜色设置列表
        entries = [self.entry_date, self.entry_time, self.entry_fields, self.entry_target, 
                   self.entry_count, self.entry_global_limit, self.entry_cost, self.entry_login_retries, 
                   self.new_netid, self.new_pass, self.log_box, self.entry_pre_fire_ms, self.entry_interval_ms,
                   self.entry_browser_limit, self.entry_wait_delay]
                   
        for entry in entries: entry.configure(fg_color=colors["input"], border_color=colors["btn"])
        for frame in self.account_frames: frame.configure(fg_color=colors["input"])
        self.save_config()
        self.refresh_order_list_ui()

    def start_edit_mode(self):
        self.is_editing = True; self.btn_edit.pack_forget(); self.btn_cancel.pack(side="right", padx=5); self.btn_save.pack(side="right", padx=5); self.add_frame.grid(); self.refresh_account_list_ui()
    def save_edit_changes(self):
        self.save_config(); self.is_editing = False; self.btn_save.pack_forget(); self.btn_cancel.pack_forget(); self.btn_edit.pack(side="right"); self.add_frame.grid_remove(); self.refresh_account_list_ui()
    def cancel_edit_changes(self):
        self.load_config_to_ui(); self.is_editing = False; self.btn_save.pack_forget(); self.btn_cancel.pack_forget(); self.btn_edit.pack(side="right"); self.add_frame.grid_remove()
    
    def refresh_account_list_ui(self):
        for f in self.account_frames: f.destroy()
        self.account_frames.clear()
        current_theme = self.theme_menu.get(); theme_colors = COLOR_THEMES.get(current_theme, COLOR_THEMES[DEFAULT_THEME_KEY])
        process_list = []
        for i, acc in enumerate(self.account_data_cache):
            item = acc.copy(); item['orig_index'] = i
            try: item['_c'] = float(item.get('credits', -1)) if item.get('credits') != '-' else -1
            except: item['_c'] = -1
            try: item['_m'] = float(item.get('cash', -1)) if item.get('cash') != '-' else -1
            except: item['_m'] = -1
            item['_t'] = (item['_c'] if item['_c']!=-1 else 0) + (item['_m'] if item['_m']!=-1 else 0)
            process_list.append(item)
        fk = self.filter_key.get(); fop = self.filter_op.get(); fval = self.filter_val.get(); filtered_list = []
        if fk != "无筛选" and fval.strip() != "":
            try:
                target_val = float(fval)
                for item in process_list:
                    check_val = 0
                    if fk == "运动时": check_val = item['_c']
                    elif fk == "余额": check_val = item['_m']
                    elif fk == "总资产": check_val = item['_t']
                    if fop == ">=": 
                        if check_val >= target_val: filtered_list.append(item)
                    else: 
                        if check_val <= target_val: filtered_list.append(item)
            except: filtered_list = process_list
        else: filtered_list = process_list
        self.current_visible_indices = [item['orig_index'] for item in filtered_list]
        sk = self.sort_key.get()
        if sk == "运动时 ▼": filtered_list.sort(key=lambda x: x['_c'], reverse=True)
        elif sk == "余额 ▼": filtered_list.sort(key=lambda x: x['_m'], reverse=True)
        elif sk == "总资产 ▼": filtered_list.sort(key=lambda x: x['_t'], reverse=True)
        for item in filtered_list:
            real_idx = item['orig_index']; acc = self.account_data_cache[real_idx]
            row = ctk.CTkFrame(self.scrollable_accounts, corner_radius=5, fg_color=theme_colors["input"], height=35); row.pack(fill="x", pady=2, padx=2)
            enabled_var = ctk.BooleanVar(value=acc.get('enabled', True))
            chk_enable = ctk.CTkCheckBox(row, text="", width=25, variable=enabled_var, command=lambda i=real_idx, v=enabled_var: self.toggle_account_enable(i, v)); chk_enable.pack(side="left", padx=(10, 5))
            ctk.CTkLabel(row, text="👤", width=30).pack(side="left")
            ctk.CTkLabel(row, text=acc['netid'], width=100, anchor="w", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=5)
            ctk.CTkLabel(row, text="••••••", width=60, anchor="w", text_color="gray").pack(side="left", padx=5)
            cr = acc.get('credits', '-'); cr_color = "#fbbf24" if cr != '-' else "gray"; ctk.CTkLabel(row, text=str(cr), width=70, anchor="center", text_color=cr_color).pack(side="left", padx=5)
            ca = acc.get('cash', '-'); ca_color = "#34d399" if ca != '-' else "gray"; ctk.CTkLabel(row, text=str(ca), width=70, anchor="center", text_color=ca_color).pack(side="left", padx=5)
            if self.is_editing: ctk.CTkButton(row, text="✖", width=30, height=25, fg_color="transparent", text_color="red", hover_color=theme_colors["card"], command=lambda r=row, idx=real_idx: self.remove_account_wrapper(r, idx)).pack(side="right", padx=5)
            self.account_frames.append(row)
        if self.is_all_selected: self.btn_toggle_all.configure(text="❎ 全不选", fg_color="#b91c1c", hover_color="#991b1b")
        else: self.btn_toggle_all.configure(text="✅ 全选可见", fg_color="#059669", hover_color="#047857")

    def toggle_select_all_visible(self):
        if not hasattr(self, 'current_visible_indices'): return
        self.is_all_selected = not self.is_all_selected
        for idx in self.current_visible_indices:
            if 0 <= idx < len(self.account_data_cache): self.account_data_cache[idx]['enabled'] = self.is_all_selected
        self.refresh_account_list_ui()
    def remove_account_wrapper(self, frame, real_index):
        if 0 <= real_index < len(self.account_data_cache): del self.account_data_cache[real_index]; self.refresh_account_list_ui()
    def toggle_account_enable(self, index, var):
        if 0 <= index < len(self.account_data_cache): self.account_data_cache[index]['enabled'] = var.get()
        current_theme = self.theme_menu.get(); theme_colors = COLOR_THEMES.get(current_theme, COLOR_THEMES[DEFAULT_THEME_KEY]); frame = self.account_frames[index]
        if var.get(): frame.configure(fg_color=theme_colors["input"])
        else: frame.configure(fg_color="#2a2a2a")
    def add_account_to_ui(self):
        n, p = self.new_netid.get(), self.new_pass.get()
        if n and p: self.account_data_cache.append({'netid': n, 'password': p, 'enabled': True}); self.refresh_account_list_ui(); self.new_netid.delete(0, "end"); self.new_pass.delete(0, "end")

    def save_config(self):
        """保存配置 (终极版：强制去除只读属性 + 重试机制)"""
        import stat # 需要导入这个模块
        
        config = self.get_config_data()
        
        max_retries = 3
        for i in range(max_retries):
            try:
                # 【核心黑科技】写入前，如果文件存在，先强制去除“只读”属性
                if os.path.exists(self.config_file):
                    os.chmod(self.config_file, stat.S_IWRITE)
                
                # 然后再正常写入
                with open(self.config_file, "w", encoding='utf-8') as f: 
                    json.dump(config, f, indent=4, ensure_ascii=False)
                break 
            
            except PermissionError:
                # 如果还是报错，说明是被其他进程（如OneDrive）死锁了，等待一下
                if i < max_retries - 1:
                    time.sleep(0.2)
                    continue
                else:
                    print(f"❌ 保存配置失败: {self.config_file} 被占用")
            except Exception as e:
                print(f"❌ 保存配置异常: {e}")
                break
    
    def load_config_to_ui(self):
        self.account_data_cache = []
        data = DEFAULT_CONFIG.copy()
        
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r", encoding='utf-8') as f: 
                    data.update(json.load(f))
            except: pass
            
        auto_date = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
        self.entry_date.delete(0, "end"); self.entry_date.insert(0, data.get("date", auto_date))
        
        self.entry_target.delete(0, "end"); self.entry_target.insert(0, data.get("target_time", "22:00"))
        self.entry_cost.delete(0, "end"); self.entry_cost.insert(0, data.get("min_cost", "30"))
        self.entry_global_limit.delete(0, "end"); self.entry_global_limit.insert(0, data.get("global_limit", "2"))
        self.entry_count.delete(0, "end"); self.entry_count.insert(0, data.get("target_count", "1"))
        self.entry_login_retries.delete(0, "end"); self.entry_login_retries.insert(0, data.get("login_retries", "5"))
        self.entry_pre_fire_ms.delete(0, "end"); self.entry_pre_fire_ms.insert(0, data.get("pre_fire_ms", "400"))
        self.entry_interval_ms.delete(0, "end"); self.entry_interval_ms.insert(0, data.get("interval_ms", "50"))
        
        # 加载并发限制
        self.entry_browser_limit.delete(0, "end"); self.entry_browser_limit.insert(0, data.get("browser_limit", "5"))
        
        # 【新增】加载自动候补及延迟
        if data.get("auto_wait", False): self.chk_auto_wait.select()
        else: self.chk_auto_wait.deselect()
        self.entry_wait_delay.delete(0, "end")
        self.entry_wait_delay.insert(0, data.get("auto_wait_delay", "3.0"))

        self.mode_var.set(data.get("mode", "scheduled"))
        theme = data.get("theme", DEFAULT_THEME_KEY)
        self.theme_menu.set(theme)
        self.after(10, lambda: self.apply_custom_theme(theme))
        
        if data.get("enable_ntp", True): self.chk_ntp.select()
        else: self.chk_ntp.deselect()
        
        accounts = data.get("accounts", [])
        for acc in accounts: 
            if 'enabled' not in acc: acc['enabled'] = True
        self.account_data_cache = accounts
        self.refresh_account_list_ui()

        saved_venue_id = data.get("venue_id")
        if saved_venue_id and self.venue_data_cache:
            target_venue = next((v for v in self.venue_data_cache if v['Identity'] == saved_venue_id), None)
            if target_venue:
                self.selected_venue_type.set(target_venue['Name'])
                self.after(100, lambda: self.on_venue_selected(target_venue['Name']))

        self.network_mode_var.set(data.get("network_mode", "校内模式"))
        if saved_venue_id: self.hidden_venue_id = saved_venue_id
        
        loaded_times = data.get("times", [])
        if isinstance(loaded_times, list): loaded_times = ",".join(loaded_times)
        self.entry_time.delete(0, "end"); self.entry_time.insert(0, loaded_times)

        loaded_fields = data.get("fields", [])
        if isinstance(loaded_fields, list): loaded_fields = ",".join(loaded_fields)
        self.entry_fields.delete("1.0", "end"); self.entry_fields.insert("1.0", loaded_fields)
        
if __name__ == "__main__":
    app = App()
    app.mainloop()
