from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
import time
from urllib.parse import urlparse, urljoin
import logging

app = Flask(__name__)
CORS(app)  # Cho phép mọi domain gọi API

# Cấu hình logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ===== CẤU HÌNH =====
DELAY_SECONDS = 3  # Thời gian chờ (giây)
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'

# ===== HÀM TRÍCH XUẤT LINK =====
def extract_links_from_html(html, base_url):
    """Trích xuất tất cả link từ HTML"""
    soup = BeautifulSoup(html, 'html.parser')
    links = []
    
    # Tìm tất cả thẻ <a>
    for a_tag in soup.find_all('a', href=True):
        href = a_tag['href']
        # Chuyển đổi link tương đối thành tuyệt đối
        absolute_url = urljoin(base_url, href)
        
        # Lấy text của link
        link_text = a_tag.get_text(strip=True)
        
        # Bỏ qua các link rỗng hoặc javascript:
        if href.startswith('#') or href.startswith('javascript:'):
            continue
            
        links.append({
            'url': absolute_url,
            'text': link_text[:100] if link_text else '',
            'title': a_tag.get('title', '')
        })
    
    # Tìm link ẩn trong các thẻ meta, script, v.v...
    # Ví dụ: link trong meta refresh
    meta_refresh = soup.find('meta', attrs={'http-equiv': 'refresh'})
    if meta_refresh and meta_refresh.get('content'):
        content = meta_refresh['content']
        match = re.search(r'URL=(.+)', content, re.IGNORECASE)
        if match:
            redirect_url = urljoin(base_url, match.group(1).strip())
            links.append({
                'url': redirect_url,
                'text': '[Meta Refresh]',
                'title': 'Redirect link'
            })
    
    return links

def find_secret_link(html, base_url):
    """Tìm link ẩn/đặc biệt (có thể là link download, API, v.v...)"""
    soup = BeautifulSoup(html, 'html.parser')
    secret_links = []
    
    # Tìm link trong các thẻ có class đặc biệt
    patterns = [
        r'(https?://[^\s"\']+\.(zip|rar|7z|pdf|docx?|xlsx?|mp4|mp3|exe|dmg))',
        r'(https?://[^\s"\']+download[^\s"\']*)',
        r'(https?://[^\s"\']+api[^\s"\']*)',
        r'(https?://[^\s"\']+secret[^\s"\']*)',
        r'(https?://[^\s"\']+token[^\s"\']*)',
        r'(https?://[^\s"\']+redirect[^\s"\']*)',
    ]
    
    # Duyệt tất cả thẻ có attribute href
    for tag in soup.find_all(href=True):
        href = tag['href']
        absolute_url = urljoin(base_url, href)
        
        for pattern in patterns:
            if re.search(pattern, absolute_url, re.IGNORECASE):
                secret_links.append({
                    'url': absolute_url,
                    'type': 'secret',
                    'matched': pattern,
                    'text': tag.get_text(strip=True)[:50]
                })
                break
    
    # Tìm link trong script tags
    for script in soup.find_all('script'):
        if script.string:
            content = script.string
            for pattern in patterns:
                matches = re.findall(pattern, content, re.IGNORECASE)
                for match in matches:
                    if isinstance(match, tuple):
                        match = match[0]
                    absolute_url = urljoin(base_url, match)
                    secret_links.append({
                        'url': absolute_url,
                        'type': 'script',
                        'matched': pattern,
                        'text': 'Found in script'
                    })
    
    return secret_links

# ===== API ROUTES =====

@app.route('/')
def index():
    """Trang chủ"""
    return render_template('index.html')

@app.route('/api/extract', methods=['POST'])
def extract_links():
    """API trích xuất link từ URL"""
    try:
        data = request.get_json()
        target_url = data.get('url')
        
        if not target_url:
            return jsonify({'error': 'Vui lòng cung cấp URL'}), 400
        
        # Validate URL
        try:
            parsed = urlparse(target_url)
            if not parsed.scheme:
                target_url = 'https://' + target_url
                parsed = urlparse(target_url)
            if parsed.scheme not in ['http', 'https']:
                return jsonify({'error': 'URL không hợp lệ'}), 400
        except:
            return jsonify({'error': 'URL không hợp lệ'}), 400
        
        logger.info(f"Bắt đầu xử lý URL: {target_url}")
        
        # Bước 1: Lấy key (mô phỏng)
        time.sleep(DELAY_SECONDS)
        fake_key = f"KEY_{int(time.time())}_{hash(target_url) % 10000}"
        logger.info(f"Đã lấy key: {fake_key}")
        
        # Bước 2: Gửi request đến URL
        headers = {
            'User-Agent': USER_AGENT,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7',
        }
        
        try:
            response = requests.get(target_url, headers=headers, timeout=15, allow_redirects=True)
            response.raise_for_status()
            html_content = response.text
            
            # Lấy URL cuối cùng (sau redirect)
            final_url = response.url
            logger.info(f"Đã tải trang: {final_url} (status: {response.status_code})")
            
        except requests.exceptions.Timeout:
            return jsonify({'error': 'Timeout: Trang web quá chậm'}), 408
        except requests.exceptions.ConnectionError:
            return jsonify({'error': 'Không thể kết nối đến server'}), 503
        except requests.exceptions.HTTPError as e:
            return jsonify({'error': f'Lỗi HTTP: {str(e)}'}), response.status_code
        except Exception as e:
            return jsonify({'error': f'Lỗi khi tải trang: {str(e)}'}), 500
        
        # Bước 3: Trích xuất tất cả link
        all_links = extract_links_from_html(html_content, final_url)
        
        # Bước 4: Tìm link ẩn đặc biệt
        secret_links = find_secret_link(html_content, final_url)
        
        # Bước 5: Lọc link trùng lặp
        seen = set()
        unique_links = []
        for link in all_links + secret_links:
            url = link['url']
            if url not in seen:
                seen.add(url)
                unique_links.append(link)
        
        # Bước 6: Phân loại link
        result = {
            'success': True,
            'original_url': target_url,
            'final_url': final_url,
            'key': fake_key,
            'total_links': len(unique_links),
            'secret_links': [link for link in unique_links if link.get('type') in ['secret', 'script']],
            'all_links': unique_links[:50],  # Giới hạn 50 link
            'domain': parsed.netloc,
            'status_code': response.status_code,
            'message': f'Đã trích xuất {len(unique_links)} link từ {final_url}'
        }
        
        logger.info(f"Hoàn tất: {len(unique_links)} links found")
        return jsonify(result), 200
        
    except Exception as e:
        logger.error(f"Lỗi: {str(e)}")
        return jsonify({'error': f'Lỗi server: {str(e)}'}), 500

@app.route('/api/health', methods=['GET'])
def health():
    """Kiểm tra server đang chạy"""
    return jsonify({'status': 'ok', 'timestamp': time.time()})

if __name__ == '__main__':
    print("=" * 60)
    print("🚀 Link Extractor Server đang chạy...")
    print(f"📂 Truy cập: http://localhost:5000")
    print(f"⏱ Thời gian chờ: {DELAY_SECONDS} giây")
    print("=" * 60)
    app.run(debug=True, host='0.0.0.0', port=5000)