"""
네이버 검색을 통한 장르 추출기 V4 (리팩토링 버전)

Version: 1.4.0
Last Updated: 2025-11-02

주요 변경사항:
- 플랫폼별 추출 로직을 독립적인 클래스로 분리
- 공통 유틸리티 함수 모듈화
- 검색 전략 패턴 적용
- 설정 관리 분리
- 유지보수성 및 확장성 대폭 개선
"""

__version__ = "1.4.0"

import requests
from bs4 import BeautifulSoup
import time
from urllib.parse import quote
from typing import Dict, List, Optional, Any

# 플랫폼 추출기
from modules.classifier.src.core.platform_extractors import (
    RidibooksExtractor,
    MunpiaExtractor,
    NovelpiaExtractor,
    NaverSeriesExtractor,
    KakaoExtractor,
    NovelnetExtractor,
    MrblueExtractor,
    QidianExtractor,
    JJWXCExtractor,
    BaiduBaikeExtractor,
    SyosetuExtractor,
    KakuyomuExtractor,
)
from modules.classifier.src.core.platform_extractors.simple_extractors import (
    JoaraExtractor,
    WebtoonguideExtractor,
    Yes24Extractor,
    KyoboExtractor,
    AladinExtractor,
)

# 유틸리티
from modules.classifier.src.core.utils.search_strategy import SearchStrategy


class NaverGenreExtractorV4:
    """네이버 검색 → 플랫폼 링크 → 장르 추출 (리팩토링 버전)"""
    
    # 장르 세분화 레벨 (숫자가 클수록 더 세분화됨)
    GENRE_SPECIFICITY = {
        '소설': 1,
        '판타지': 2,
        '현판': 3,
        '퓨판': 3,
        '겜판': 3,
        '무협': 3,
        '선협': 3,
        '로판': 3,
        '언정': 3,
        'SF': 3,
        '미스터리': 3,
        '밀리터리': 3,
        '패러디': 3,
        '역사': 4,  # 역사는 퓨판보다 더 구체적
        '스포츠': 4,  # 스포츠는 현판보다 더 구체적
    }
    
    def __init__(self, naver_api_config: Optional[Dict[str, Any]] = None):
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
            'Accept-Language': 'ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7',
            'Referer': 'https://www.naver.com/',
            'Sec-Ch-Ua': '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
            'Sec-Ch-Ua-Mobile': '?0',
            'Sec-Ch-Ua-Platform': '"Windows"',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'same-site',
            'Sec-Fetch-User': '?1',
            'Upgrade-Insecure-Requests': '1',
        }
        self.session = requests.Session()
        self.session.headers.update(self.headers)
        
        # 네이버 API 설정
        self.naver_api_config: Optional[Dict[str, Any]] = naver_api_config
        self.use_api = naver_api_config is not None and \
                       'client_id' in naver_api_config and \
                       'client_secret' in naver_api_config
        self.api_mode = None  # 'ncp' | 'legacy' | None (자동 감지)
        
        # 검색 결과 캐시
        self.search_cache = {}
        
        # 장르 매핑
        self.genre_mapping = self._init_genre_mapping()
        
        # 플랫폼 추출기 초기화
        self.extractors = self._init_extractors()
        
        # 재매핑 키워드
        self.remapping_keywords = self._init_remapping_keywords()
        
        # 로거 (옵션)
        self.logger = None

    def set_logger(self, logger):
        """로거 설정"""
        self.logger = logger
        
    def _log(self, msg: str):
        """로그 출력 (터미널 + 파일)"""
        if self.logger:
            self.logger.debug(msg)
        print(msg)
    
    def _init_genre_mapping(self) -> Dict[str, str]:
        """장르 매핑 초기화"""
        return {
            # 판타지 계열
            '판타지': '판타지',
            '퓨전판타지': '퓨판',
            '퓨전 판타지': '퓨판',
            '퓨전': '퓨판',
            '현대판타지': '현판',
            '현대 판타지': '현판',
            '현판': '현판',
            '게임판타지': '겜판',
            '게임 판타지': '겜판',
            '게임': '겜판',
            
            # 무협/선협
            '무협': '무협',
            '무협 소설': '무협',
            '전통 무협': '무협',
            '선협': '선협',
            
            # 로맨스 계열
            '로맨스': '로판',
            '로맨스판타지': '로판',
            '로맨스 판타지': '로판',
            '로판': '로판',
            'BL': '로판',
            '언정': '언정',
            
            # 기타
            'SF': 'SF',
            '스포츠': '스포츠',
            '스포츠물': '스포츠',
            '역사': '역사',
            '역사물': '역사',
            '대체역사': '역사',
            '대체 역사물': '역사',
            '정통판타지': '판타지',
            '정통 판타지': '판타지',
            '미스터리': '미스터리',
            '소설': '소설',
            '해외 소설': '소설',
            '라이트노벨': '판타지',
            '팬픽': '판타지',
            '팬픽션': '판타지',
            '패러디': '패러디',  # v1.3.12: 패러디 장르 독립
            '밀리터리': '밀리터리',
            '전쟁 밀리터리': '밀리터리',
            '전쟁': '밀리터리',
            '현대': '현판',
        }
    
    def _init_extractors(self) -> List[Any]:
        """플랫폼 추출기 초기화 (우선순위 순)"""
        # 우선순위: 리디북스 > 문피아 > 네이버시리즈 > 카카오페이지 > 소설넷 > 노벨피아 > 조아라 > 치뎬 > 진장 > 바이두백과 > 나로우 > 카쿠요무 > 웹툰가이드 > 미스터블루 > 교보문고 > YES24 > 알라딘
        extractors = [
            RidibooksExtractor(self.genre_mapping, self.headers),
            MunpiaExtractor(self.genre_mapping, self.headers),
            NaverSeriesExtractor(self.genre_mapping, self.headers),
            KakaoExtractor(self.genre_mapping, self.headers),
            NovelnetExtractor(self.genre_mapping, self.headers),
            NovelpiaExtractor(self.genre_mapping, self.headers),
            JoaraExtractor(self.genre_mapping, self.headers),
            QidianExtractor(self.genre_mapping, self.headers),
            JJWXCExtractor(self.genre_mapping, self.headers),
            BaiduBaikeExtractor(self.genre_mapping, self.headers),
            SyosetuExtractor(self.genre_mapping, self.headers),
            KakuyomuExtractor(self.genre_mapping, self.headers),
            WebtoonguideExtractor(self.genre_mapping, self.headers),
            MrblueExtractor(self.genre_mapping, self.headers),
            KyoboExtractor(self.genre_mapping, self.headers),
            Yes24Extractor(self.genre_mapping, self.headers),
            AladinExtractor(self.genre_mapping, self.headers),
        ]
        
        # 우선순위로 정렬
        return sorted(extractors, key=lambda x: x.priority)
    
    def _init_remapping_keywords(self) -> Dict[str, Dict]:
        """재매핑 키워드 초기화 (엄격한 조건)"""
        return {
            '스포츠': {
                'keywords': [
                    '축구', '야구', '농구', '배구', '테니스', '골프', '선수', '코치', '감독', '호타', '준족',
                    '스트라이커', '발롱도르', '골키퍼', '미드필더', '공격수', '득점왕', '투수', '타자', '홈런'
                ],
                'exclude': ['영화', '드라마', '연극', '공연', '마왕', '용사', '마법'],
                'from_genres': ['현판', '판타지', '겜판', '언정'],
                'min_keywords': 1  # 발롱도르, 스트라이커 등 고유 스포츠 키워드는 1개만 있어도 재매핑
            },
            '역사': {
                'keywords': ['조선', '고려', '삼국시대', '삼국지', '왕조', '황제', '제국', '전쟁', '임진왜란', '병자호란', '외교관', '봉건', '이성계', '인조반정'],
                'exclude': ['사이버펑크', '네오', '미래', 'SF', '우주', '마왕', '용사', '마법', '던전', '게이트'],
                'from_genres': ['판타지', '현판'],  # 현판도 역사로 재분류 가능
                'min_keywords': 2  # 최소 2개 키워드 필요
            },
            '겜판': {
                'keywords': ['게임', 'VR', '가상현실', '레벨업', '스킬', '아이템', 'NPC', '플레이어'],
                'exclude': [],
                'from_genres': ['판타지', '퓨판'],
                'min_keywords': 2  # 최소 2개 키워드 필요
            },
            '퓨판': {
                'keywords': ['회귀', '환생', '빙의', '차원', '이계', '전이', '귀환', '돌아왔다', '가문의 서자', '서자가 돌아왔다'],
                'exclude': [],
                'from_genres': ['판타지', '역사'],
                'min_keywords': 1  # 1개만 있어도 OK
            },
            '현판': {
                'keywords': ['대치동', '파견 회사', '파견회사'],
                'exclude': [],
                'from_genres': ['겜판', '판타지'],
                'min_keywords': 1
            },
        }
    
    def extract_genre_from_title(self, title: str, country: str = "UNKNOWN") -> Dict[str, Any]:
        """제목으로 장르 추출 (메인 진입점)"""
        # 검색 전략 생성
        strategy = SearchStrategy(title, country=country)
        strategy.log_info()
        
        # 캐시 확인
        main_title = strategy.main_title
        if main_title in self.search_cache:
            print(f"  [캐시 사용] 이전 검색 결과 재사용")
            return self.search_cache[main_title].copy()
        
        # API 사용 여부 로그
        if self.use_api:
            print(f"  [검색 방식] 네이버 검색 API 사용")
        else:
            print(f"  [검색 방식] 웹 크롤링 사용")
        
        # 검색 쿼리 목록 가져오기
        queries = strategy.get_search_queries()
        
        # 각 쿼리로 검색 시도
        for query_info in queries:
            query = query_info['query']
            description = query_info['description']
            
            print(f"  [검색 {query_info['priority']}차] {description}: {query}")
            
            result = self._search_with_query(query, main_title, strategy)
            
            if result and result.get('genre'):
                # 캐시에 저장
                self.search_cache[main_title] = result
                return result
        
        # 최종 실패
        print(f"  [최종 실패] 장르를 찾을 수 없습니다")
        print()
        
        result = {
            'genre': None,
            'confidence': 0.0,
            'source': 'none',
            'raw_genre': None,
            'url': None
        }
        
        self.search_cache[main_title] = result
        return result
    
    def _search_with_query(self, query: str, title: str, strategy) -> Optional[Dict[str, Any]]:
        """쿼리로 검색 및 장르 추출"""
        if self.use_api:
            return self._search_with_api(query, title, strategy)
        else:
            return self._search_with_web(query, title, strategy)
    
    def _search_with_api(self, query: str, title: str, strategy) -> Optional[Dict[str, Any]]:
        """네이버 검색 API 사용 (NAVER API HUB 및 Legacy 오픈API 하이브리드 지원)"""
        if not self.naver_api_config:
            return None
        config = self.naver_api_config
        try:
            client_id = config['client_id']
            client_secret = config['client_secret']
            
            # 사용자 지정 URL 또는 기본 엔드포인트 결정
            custom_url = config.get('api_url')
            
            # 엔드포인트 및 헤더 모드 결정
            if custom_url:
                api_url = custom_url
                is_ncp = ("ntruss.com" in api_url) or ("naverapihub" in api_url)
            elif self.api_mode == 'ncp':
                api_url = "https://naverapihub.apigw.ntruss.com/search/v1/webkr"
                is_ncp = True
            else:
                api_url = "https://openapi.naver.com/v1/search/webkr.json"
                is_ncp = False
            
            params = {
                "query": query,
                "display": 10,
                "start": 1,
                "sort": "sim"
            }
            if is_ncp:
                params["format"] = "json"
                headers = {
                    "X-NCP-APIGW-API-KEY-ID": client_id,
                    "X-NCP-APIGW-API-KEY": client_secret
                }
            else:
                headers = {
                    "X-Naver-Client-Id": client_id,
                    "X-Naver-Client-Secret": client_secret
                }
            
            response = requests.get(api_url, headers=headers, params=params, timeout=10)
            
            # 401/403 인증 오류 시 지능형 교차 시도 (Auto-Negotiation)
            if response.status_code in (401, 403) and self.api_mode is None and not custom_url:
                err_detail = ""
                try:
                    err_json = response.json()
                    err_detail = err_json.get('errorMessage') or err_json.get('message', '')
                except Exception:
                    pass
                
                # 레거시 실패 시 NCP HUB 엔드포인트로 1회 교차 시도
                if not is_ncp:
                    fallback_url = "https://naverapihub.apigw.ntruss.com/search/v1/webkr"
                    fallback_params = dict(params, format="json")
                    fallback_headers = {
                        "X-NCP-APIGW-API-KEY-ID": client_id,
                        "X-NCP-APIGW-API-KEY": client_secret
                    }
                    try:
                        fb_res = requests.get(fallback_url, headers=fallback_headers, params=fallback_params, timeout=10)
                        if fb_res.status_code == 200:
                            self.api_mode = 'ncp'
                            self._log("  [API 전환] NAVER API HUB (클라우드) 엔드포인트 자동 감지 및 전환 성공")
                            response = fb_res
                    except Exception:
                        pass
                else:
                    # NCP 실패 시 레거시 오픈API로 1회 교차 시도
                    fallback_url = "https://openapi.naver.com/v1/search/webkr.json"
                    fallback_headers = {
                        "X-Naver-Client-Id": client_id,
                        "X-Naver-Client-Secret": client_secret
                    }
                    try:
                        fb_res = requests.get(fallback_url, headers=fallback_headers, params=params, timeout=10)
                        if fb_res.status_code == 200:
                            self.api_mode = 'legacy'
                            self._log("  [API 전환] 레거시 네이버 오픈API 엔드포인트 자동 감지 및 전환 성공")
                            response = fb_res
                    except Exception:
                        pass

            if response.status_code == 200:
                if self.api_mode is None:
                    self.api_mode = 'ncp' if is_ncp else 'legacy'
            else:
                err_msg = ""
                try:
                    err_json = response.json()
                    err_msg = f" - {err_json.get('errorMessage') or err_json.get('message', '')}"
                except Exception:
                    pass
                if response.status_code in (401, 403):
                    self._log(f"  [API 오류 {response.status_code}] 네이버 API 인증 실패{err_msg} (NAVER API HUB 신규 키 또는 Client ID/Secret 확인 요망) → 웹 크롤링 시도")
                    self.use_api = False  # 인증 실패 시 반복 호출 방지 (Circuit Breaker)
                else:
                    self._log(f"  [API 오류] 상태 코드: {response.status_code}{err_msg} → 웹 크롤링 시도")
                return self._search_with_web(query, title, strategy)
            
            data = response.json()
            items = data.get('items', [])
            
            print(f"  [API 응답] {len(items)}개 결과")
            
            # API 결과가 0개인 경우 웹 크롤링으로 폴백
            if len(items) == 0:
                print(f"  [API 폴백] 결과 없음 → 웹 크롤링 시도")
                return self._search_with_web(query, title, strategy)
            
            # 플랫폼 링크 추출
            platform_links = self._extract_platform_links(items)
            
            # 플랫폼별로 장르 추출 시도
            res = self._extract_from_platforms(platform_links, title, strategy)
            if res and res.get('genre'):
                return res
                
            # Direct 플랫폼 크롤링 실패 시 API 검색 스니펫 분석
            api_items = []
            for item in items:
                api_items.append({
                    'title': item.get('title', ''),
                    'snippet': item.get('description', ''),
                    'url': item.get('link', '')
                })
            snippet_res = self._extract_from_snippets(api_items, title, strategy)
            if snippet_res:
                return snippet_res
                
            return None
            
        except Exception as e:
            # 인코딩 오류 방지
            error_msg = str(e)[:100].encode('utf-8', errors='ignore').decode('utf-8')
            print(f"  [API 오류] {type(e).__name__}: {error_msg}")
            return None
    
    def _search_with_web(self, query: str, title: str, strategy) -> Optional[Dict[str, Any]]:
        """웹 크롤링 사용 (모던 세션 및 WAF 403 방어 + Circuit Breaker + 모바일 폴백)"""
        if getattr(self, 'web_blocked', False):
            return None
            
        try:
            encoded_query = quote(query)
            url = f"https://search.naver.com/search.naver?query={encoded_query}"
            
            response = self.session.get(url, timeout=5)
            
            # WAF 403 차단 시 모바일 네이버(m.search.naver.com)로 폴백 시도
            if response.status_code != 200:
                if response.status_code == 403:
                    print("  [네이버 WAF 403] 데스크톱 차단 감지 → 모바일 네이버(m.search.naver.com) 폴백 시도")
                    m_headers = {
                        'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1',
                        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                        'Accept-Language': 'ko-KR,ko;q=0.9'
                    }
                    m_url = f"https://m.search.naver.com/search.naver?query={encoded_query}"
                    m_resp = self.session.get(m_url, headers=m_headers, timeout=5)
                    if m_resp.status_code == 200:
                        response = m_resp
                    else:
                        self.waf_block_count = getattr(self, 'waf_block_count', 0) + 1
                        if self.waf_block_count >= 3:
                            self.web_blocked = True
                        return None
                else:
                    print(f"  [HTTP 오류] 상태 코드: {response.status_code}")
                    return None
            
            soup = BeautifulSoup(response.text, 'html.parser')
            all_links = soup.find_all('a', href=True)
            
            print(f"  [전체 링크] {len(all_links)}개")
            
            # 플랫폼 링크 추출
            platform_links = self._extract_platform_links_from_soup(all_links)
            
            # 플랫폼별로 장르 추출 시도
            res = self._extract_from_platforms(platform_links, title, strategy)
            if res and res.get('genre'):
                return res
                
            # Direct 플랫폼 크롤링 실패 시 웹 검색 스니펫 분석
            web_items = []
            for container in soup.find_all(['li', 'div', 'section']):
                text = container.get_text(separator=' ', strip=True)
                # 너무 짧거나(15자 이하) 너무 긴 거대 페이지 래퍼(800자 초과)는 검색 스니펫이 아님
                if text and 15 < len(text) <= 800:
                    a_tag = container.find('a', href=True)
                    url_val = a_tag['href'] if a_tag else ''
                    web_items.append({
                        'title': text[:100],
                        'snippet': text,
                        'url': url_val
                    })
            snippet_res = self._extract_from_snippets(web_items, title, strategy)
            if snippet_res:
                return snippet_res
                
            return None
            
        except Exception as e:
            # 인코딩 오류 방지
            error_msg = str(e)[:100].encode('utf-8', errors='ignore').decode('utf-8')
            self._log(f"  [웹 크롤링 오류] {type(e).__name__}: {error_msg}")
            return None
    
    def _extract_platform_links(self, items: List[Dict]) -> Dict[str, List]:
        """API 응답에서 플랫폼 링크 추출"""
        platform_links = {
            'ridibooks': [],
            'munpia': [],
            'novelpia': [],
            'joara': [],
            'naver_series': [],
            'kakao': [],
            'novelnet': [],
            'qidian': [],
            'jjwxc': [],
            'baike': [],
            'syosetu': [],
            'kakuyomu': [],
            'webtoonguide': [],
            'mrblue': [],
            'yes24': [],
            'kyobo': [],
            'aladin': []
        }
        
        for item in items:
            link = item.get('link', '')
            
            if 'ridibooks.com/books/' in link:
                platform_links['ridibooks'].append(link)
            elif 'munpia.com/novel/' in link or 'novel.munpia.com' in link:
                platform_links['munpia'].append(link)
            elif 'novelpia.com/novel/' in link:
                platform_links['novelpia'].append(link)
            elif 'joara.com' in link and '/book/' in link:
                platform_links['joara'].append(link)
            elif 'series.naver.com' in link:
                platform_links['naver_series'].append(link)
            elif 'page.kakao.com/content/' in link:
                platform_links['kakao'].append(link)
            elif 'novelnet.co.kr' in link or 'novel.naver.com' in link or 'ssn.so' in link:
                platform_links['novelnet'].append(link)
            elif 'qidian.com' in link:
                platform_links['qidian'].append(link)
            elif 'jjwxc.net' in link or 'jjwxc.com' in link:
                platform_links['jjwxc'].append(link)
            elif 'baike.baidu.com' in link:
                platform_links['baike'].append(link)
            elif 'syosetu.com' in link or 'syosetu.org' in link:
                platform_links['syosetu'].append(link)
            elif 'kakuyomu.jp' in link:
                platform_links['kakuyomu'].append(link)
            elif 'webtoonguide.com' in link:
                platform_links['webtoonguide'].append(link)
            elif 'mrblue.com' in link:
                platform_links['mrblue'].append(link)
            elif 'yes24.com/product/goods/' in link:
                platform_links['yes24'].append(link)
            elif 'kyobobook.co.kr' in link and '/detail/' in link:
                platform_links['kyobo'].append(link)
            elif 'aladin.co.kr' in link:
                platform_links['aladin'].append(link)
        
        return platform_links
    
    def _extract_platform_links_from_soup(self, links: List) -> Dict[str, List]:
        """BeautifulSoup 링크에서 플랫폼 링크 추출 (URL만 추출, 중복 제거, 리다이렉트 URL 대응)"""
        import urllib.parse
        
        platform_links = {
            'ridibooks': [],
            'munpia': [],
            'novelpia': [],
            'joara': [],
            'naver_series': [],
            'kakao': [],
            'novelnet': [],
            'qidian': [],
            'jjwxc': [],
            'baike': [],
            'syosetu': [],
            'kakuyomu': [],
            'webtoonguide': [],
            'mrblue': [],
            'yes24': [],
            'kyobo': [],
            'aladin': []
        }
        
        # 중복 제거를 위한 set
        seen_urls = {
            'ridibooks': set(),
            'munpia': set(),
            'novelpia': set(),
            'joara': set(),
            'naver_series': set(),
            'kakao': set(),
            'novelnet': set(),
            'qidian': set(),
            'jjwxc': set(),
            'baike': set(),
            'syosetu': set(),
            'kakuyomu': set(),
            'webtoonguide': set(),
            'mrblue': set(),
            'yes24': set(),
            'kyobo': set(),
            'aladin': set()
        }
        
        for link in links:
            href = link.get('href', '')
            if not href:
                continue
                
            # URL 디코딩 (cr.naver.com 등 리다이렉트 URL 대응)
            unquoted_href = urllib.parse.unquote(href)
            target_url = href
            if 'u=' in unquoted_href:
                try:
                    parts = unquoted_href.split('u=')
                    if len(parts) > 1:
                        target_url = parts[1].split('&')[0]
                except Exception:
                    target_url = unquoted_href
            else:
                target_url = unquoted_href
            
            # URL 정규화 (쿼리 파라미터 기준으로 중복 판단)
            normalized_url = target_url.split('?')[0] if '?' in target_url else target_url
            
            # URL만 추출 (중복 제거)
            if 'ridibooks.com/books/' in target_url and normalized_url not in seen_urls['ridibooks']:
                platform_links['ridibooks'].append(target_url)
                seen_urls['ridibooks'].add(normalized_url)
            elif ('munpia.com/novel/' in target_url or 'novel.munpia.com' in target_url) and normalized_url not in seen_urls['munpia']:
                platform_links['munpia'].append(target_url)
                seen_urls['munpia'].add(normalized_url)
            elif 'novelpia.com/novel/' in target_url and normalized_url not in seen_urls['novelpia']:
                platform_links['novelpia'].append(target_url)
                seen_urls['novelpia'].add(normalized_url)
            elif 'joara.com' in target_url and '/book/' in target_url and normalized_url not in seen_urls['joara']:
                platform_links['joara'].append(target_url)
                seen_urls['joara'].add(normalized_url)
            elif 'series.naver.com' in target_url and normalized_url not in seen_urls['naver_series']:
                if '/search/' not in target_url:
                    platform_links['naver_series'].append(target_url)
                    seen_urls['naver_series'].add(normalized_url)
            elif 'page.kakao.com/content/' in target_url and normalized_url not in seen_urls['kakao']:
                platform_links['kakao'].append(target_url)
                seen_urls['kakao'].add(normalized_url)
            elif ('novelnet.co.kr' in target_url or 'novel.naver.com' in target_url or 'ssn.so' in target_url) and normalized_url not in seen_urls['novelnet']:
                platform_links['novelnet'].append(target_url)
                seen_urls['novelnet'].add(normalized_url)
            elif 'qidian.com' in target_url and normalized_url not in seen_urls['qidian']:
                platform_links['qidian'].append(target_url)
                seen_urls['qidian'].add(normalized_url)
            elif ('jjwxc.net' in target_url or 'jjwxc.com' in target_url) and normalized_url not in seen_urls['jjwxc']:
                platform_links['jjwxc'].append(target_url)
                seen_urls['jjwxc'].add(normalized_url)
            elif 'baike.baidu.com' in target_url and normalized_url not in seen_urls['baike']:
                platform_links['baike'].append(target_url)
                seen_urls['baike'].add(normalized_url)
            elif ('syosetu.com' in target_url or 'syosetu.org' in target_url) and normalized_url not in seen_urls['syosetu']:
                platform_links['syosetu'].append(target_url)
                seen_urls['syosetu'].add(normalized_url)
            elif 'kakuyomu.jp' in target_url and normalized_url not in seen_urls['kakuyomu']:
                platform_links['kakuyomu'].append(target_url)
                seen_urls['kakuyomu'].add(normalized_url)
            elif 'webtoonguide.com' in target_url and normalized_url not in seen_urls['webtoonguide']:
                platform_links['webtoonguide'].append(target_url)
                seen_urls['webtoonguide'].add(normalized_url)
            elif 'mrblue.com' in target_url and normalized_url not in seen_urls['mrblue']:
                platform_links['mrblue'].append(target_url)
                seen_urls['mrblue'].add(normalized_url)
            elif 'yes24.com/product/goods/' in target_url and normalized_url not in seen_urls['yes24']:
                platform_links['yes24'].append(target_url)
                seen_urls['yes24'].add(normalized_url)
            elif 'kyobobook.co.kr' in target_url and '/detail/' in target_url and normalized_url not in seen_urls['kyobo']:
                platform_links['kyobo'].append(target_url)
                seen_urls['kyobo'].add(normalized_url)
            elif 'aladin.co.kr' in target_url and normalized_url not in seen_urls['aladin']:
                platform_links['aladin'].append(target_url)
                seen_urls['aladin'].add(normalized_url)
        
        return platform_links
    
    def _extract_from_platforms(self, platform_links: Dict[str, List], title: str, strategy) -> Optional[Dict[str, Any]]:
        """플랫폼별로 장르 추출 시도 (우선순위 순)"""
        # 링크 개수 및 URL 로깅
        link_counts = []
        platform_name_map = {
            'ridibooks': '리디북스',
            'munpia': '문피아',
            'novelpia': '노벨피아',
            'joara': '조아라',
            'naver_series': '네이버시리즈',
            'kakao': '카카오페이지',
            'novelnet': '소설넷',
            'qidian': '치뎬',
            'jjwxc': '진장문학성',
            'baike': '바이두백과',
            'syosetu': '소설가가되자',
            'kakuyomu': '카쿠요무',
            'webtoonguide': '웹툰가이드',
            'mrblue': '미스터블루',
            'yes24': 'YES24',
            'kyobo': '교보문고',
            'aladin': '알라딘'
        }
        
        for platform, links in platform_links.items():
            if links:
                name = platform_name_map.get(platform, platform)
                # 실제 표시되는 개수 (최대 3개)
                display_count = min(len(links), 3)
                link_counts.append(f"{name}({display_count}개)")
        
        if link_counts:
            self._log(f"  [관련 링크] {', '.join(link_counts)}")
            
            # 각 플랫폼별 URL 상세 로깅 (인코딩 오류 방지)
            for platform, links in platform_links.items():
                if links:
                    name = platform_name_map.get(platform, platform)
                    # 실제 표시할 링크 개수 (최대 3개)
                    display_count = min(len(links), 3)
                    for idx in range(display_count):
                        link = links[idx]
                        # URL 추출 (dict 또는 문자열)
                        if isinstance(link, dict):
                            url = link.get('link', '')
                        else:
                            url = str(link)
                        
                        if url:
                            try:
                                # URL 정리 (쿼리 파라미터 제거하여 깔끔하게)
                                # 예: https://series.naver.com/novel/detail.nhn?originalProductId=466209&...
                                # → https://series.naver.com/novel/detail.nhn?originalProductId=466209
                                if '?' in url:
                                    base_url, query_string = url.split('?', 1)
                                    # 주요 파라미터만 유지
                                    import urllib.parse
                                    params = urllib.parse.parse_qs(query_string)
                                    
                                    # 플랫폼별 주요 파라미터
                                    key_params = []
                                    if 'series.naver.com' in url:
                                        if 'productNo' in params:
                                            key_params.append(f"productNo={params['productNo'][0]}")
                                        elif 'originalProductId' in params:
                                            key_params.append(f"originalProductId={params['originalProductId'][0]}")
                                    elif 'page.kakao.com' in url:
                                        # 카카오페이지는 쿼리 파라미터 없음
                                        url = base_url
                                    else:
                                        # 기타 플랫폼은 첫 번째 파라미터만 유지
                                        if params:
                                            first_key = list(params.keys())[0]
                                            key_params.append(f"{first_key}={params[first_key][0]}")
                                    
                                    if key_params:
                                        url = f"{base_url}?{'&'.join(key_params)}"
                                    else:
                                        url = base_url
                                
                                self._log(f"    [{name} {idx + 1}] {url}")
                            except UnicodeEncodeError:
                                # 인코딩 오류 시 ASCII로 변환
                                url_safe = url.encode('ascii', errors='ignore').decode('ascii')
                                self._log(f"    [{name} {idx + 1}] {url_safe}")
                            except Exception:
                                # 파싱 오류 시 원본 URL 표시
                                self._log(f"    [{name} {idx + 1}] {url}")
        else:
            self._log(f"  [관련 링크 없음]")
            return None
        
        # 리디북스와 문피아가 함께 있는지 확인
        has_ridibooks = bool(platform_links.get('ridibooks'))
        has_munpia = bool(platform_links.get('munpia'))
        
        if has_ridibooks and has_munpia:
            self._log(f"  [다중 플랫폼] 리디북스와 문피아 모두 확인하여 세분화된 장르 추론")
        
        # 각 추출기로 시도 (우선순위 순)
        fallback_result = None  # "소설" 같은 일반적인 장르를 임시 저장
        hyunpan_result = None  # 네이버시리즈/카카오페이지의 "현판" 결과 임시 저장
        fantasy_result = None  # 네이버시리즈/카카오페이지의 "판타지" 결과 임시 저장
        ridibooks_result = None  # 리디북스 결과 임시 저장
        munpia_result = None  # 문피아 결과 임시 저장
        
        # 국가별 플랫폼 추출기 우선순위 동적 재정렬
        target_country = getattr(strategy, 'country', 'UNKNOWN')
        extractors_to_try = list(self.extractors)
        if target_country == 'CN':
            cn_platforms = {'치뎬', '진장문학성', '바이두백과'}
            extractors_to_try.sort(key=lambda x: (0 if x.platform_name in cn_platforms else (1 if x.priority < 10 else 2), x.priority))
        elif target_country == 'JP':
            jp_platforms = {'소설가가되자', '카쿠요무'}
            extractors_to_try.sort(key=lambda x: (0 if x.platform_name in jp_platforms else (1 if x.priority < 10 else 2), x.priority))
        elif target_country == 'KR':
            kr_platforms = {'리디북스', '문피아', '네이버시리즈', '카카오페이지', '소설넷', '노벨피아', '조아라'}
            extractors_to_try.sort(key=lambda x: (0 if x.platform_name in kr_platforms else (1 if x.priority < 10 else 2), x.priority))

        for extractor in extractors_to_try:
            platform_key = self._get_platform_key(extractor.platform_name)
            links = platform_links.get(platform_key, [])
            
            if not links:
                continue
            
            # 저자명 전달 (예외 처리 추가)
            try:
                result = extractor.extract_genre(links, title, author=strategy.author)
            except Exception as e:
                # 개별 플랫폼 오류는 무시하고 다음 플랫폼 시도
                error_msg = str(e)[:100].encode('utf-8', errors='ignore').decode('utf-8')
                self._log(f"  [{extractor.platform_name}] 추출 오류: {type(e).__name__}: {error_msg}")
                continue
            
            if result and result.get('genre'):
                # 리디북스와 문피아가 함께 있는 경우, 두 플랫폼 결과를 모두 저장
                if has_ridibooks and has_munpia:
                    if extractor.platform_name == '리디북스':
                        ridibooks_result = result
                        self._log(f"  [리디북스] '{result['genre']}' 추출 → 문피아도 확인")
                        continue
                    elif extractor.platform_name == '문피아':
                        munpia_result = result
                        self._log(f"  [문피아] '{result['genre']}' 추출")
                        
                        # 두 플랫폼 결과를 비교하여 더 세분화된 장르 선택
                        if ridibooks_result:
                            final_result = self._compare_and_select_genre(ridibooks_result, munpia_result, title)
                            self._log(f"  [최종선택] {final_result['source']}: {final_result['genre']}")
                            print()
                            return final_result
                        else:
                            # 리디북스 결과가 없으면 문피아 결과 사용
                            self._log(f"  [최종선택] 문피아: {result['genre']}")
                            print()
                            return result
                
                # 네이버시리즈/카카오페이지에서 "현판"이고 스포츠 체크가 필요한 경우
                if result.get('needs_sports_check') and result['genre'] == '현판':
                    hyunpan_result = result
                    self._log(f"  [{extractor.platform_name}] '현판' 추출 → 다른 플랫폼에서 스포츠 여부 확인")
                    continue
                
                # 네이버시리즈/카카오페이지에서 "판타지"이고 세분화가 필요한 경우
                if result.get('needs_fantasy_refinement') and result['genre'] == '판타지':
                    fantasy_result = result
                    self._log(f"  [{extractor.platform_name}] '판타지' 추출 → 다른 플랫폼에서 세분화 확인 (역사/겜판/퓨판)")
                    continue
                
                # 현판 체크 중이고 스포츠를 발견한 경우 (재매핑 전에 체크)
                if hyunpan_result and result['genre'] == '스포츠':
                    self._log(f"  [{extractor.platform_name}] '{result['genre']}' 확인됨 → 현판 대신 {result['genre']} 선택")
                    self._log(f"  [최종선택] {extractor.platform_name}: {result['genre']}")
                    print()
                    return result
                if hyunpan_result and result['genre'] != '스포츠':
                    self._log(f"  [{extractor.platform_name}] '{result['genre']}' (스포츠 아님) → 기존 '현판' 유지")
                    continue
                
                # 판타지 세분화 체크 중이고 역사/겜판/퓨판/스포츠를 발견한 경우
                if fantasy_result and result['genre'] in ['역사', '겜판', '퓨판', '스포츠']:
                    if extractor.platform_name == '소설넷' and result['genre'] in ['겜판', '역사']:
                        self._log(f"  [{extractor.platform_name}] 커뮤니티 태그 '{result['genre']}'는 공식 플랫폼 판타지 세분화에서 제외 → 스킵")
                        continue
                    print(f"  [{extractor.platform_name}] '{result['genre']}' 확인됨 → 판타지 대신 {result['genre']} 선택")
                    print(f"  [최종선택] {extractor.platform_name}: {result['genre']}")
                    print()
                    return result
                
                # [Fix] fantasy_result 대기 중인데 동일한 '판타지'가 또 나오면 스킵
                if fantasy_result and result['genre'] == '판타지':
                    self._log(f"  [{extractor.platform_name}] '판타지' 중복 → 스킵")
                    continue
                
                # [Fix] ridibooks_result(고우선순위)가 이미 세분화된 장르를 갖고 있으면
                # 낮은 우선순위 플랫폼의 덜 세분화된 결과는 스킵
                if ridibooks_result and ridibooks_result['genre'] != '소설':
                    current_specificity = self.GENRE_SPECIFICITY.get(result['genre'], 2)
                    ridi_specificity = self.GENRE_SPECIFICITY.get(ridibooks_result['genre'], 2)
                    if ridi_specificity >= current_specificity:
                        self._log(f"  [{extractor.platform_name}] '{result['genre']}' ≤ 리디북스 '{ridibooks_result['genre']}' → 스킵")
                        continue
                
                # 재매핑 적용
                remapped_genre = self._remap_genre_by_keywords(result['genre'], title)
                if remapped_genre != result['genre']:
                    print(f"  [재매핑] {result['genre']} → {remapped_genre}")
                    result['genre'] = remapped_genre
                    result['confidence'] = max(0.85, result.get('confidence', 0.95) - 0.03)
                    
                    # 재매핑 후에도 스포츠 체크
                    if hyunpan_result and result['genre'] == '스포츠':
                        print(f"  [{extractor.platform_name}] '{result['genre']}' 확인됨 (재매핑 후) → 현판 대신 {result['genre']} 선택")
                        print(f"  [최종선택] {extractor.platform_name}: {result['genre']}")
                        print()
                        return result
                    
                    # 재매핑 후에도 판타지 세분화 체크
                    if fantasy_result and result['genre'] in ['역사', '겜판', '퓨판', '스포츠']:
                        if extractor.platform_name == '소설넷' and result['genre'] in ['겜판', '역사']:
                            continue
                        print(f"  [{extractor.platform_name}] '{result['genre']}' 확인됨 (재매핑 후) → 판타지 대신 {result['genre']} 선택")
                        print(f"  [최종선택] {extractor.platform_name}: {result['genre']}")
                        print()
                        return result
                
                # "소설"은 너무 일반적이므로 다음 플랫폼 확인
                if result['genre'] == '소설':
                    if not fallback_result:
                        fallback_result = result
                        print(f"  [{extractor.platform_name}] 장르 '소설' 추출 → 더 구체적인 장르 찾기 위해 다음 플랫폼 확인")
                    continue
                
                print(f"  [최종선택] {extractor.platform_name}: {result['genre']}")
                print()
                return result
        
        # 리디북스만 있고 문피아가 없는 경우
        if ridibooks_result and not munpia_result:
            if hyunpan_result:
                self._log(f"  [최종선택] {hyunpan_result.get('source', '네이버시리즈')}: {hyunpan_result['genre']}")
                print(f"  [최종선택] {hyunpan_result.get('source', '네이버시리즈')}: {hyunpan_result['genre']}")
                print()
                return hyunpan_result
            print(f"  [최종선택] 리디북스: {ridibooks_result['genre']}")
            print()
            return ridibooks_result
        
        # 현판만 있고 다른 플랫폼에서 스포츠를 찾지 못한 경우
        if hyunpan_result:
            print(f"  [스포츠 미확인] 다른 플랫폼에서 스포츠 없음 → 현판 사용")
            print(f"  [최종선택] 현판")
            print()
            return hyunpan_result
        
        # 판타지만 있고 다른 플랫폼에서 세분화를 찾지 못한 경우
        if fantasy_result:
            print(f"  [세분화 미확인] 다른 플랫폼에서 역사/겜판/퓨판 없음 → 판타지 사용")
            print(f"  [최종선택] 판타지")
            print()
            return fantasy_result
        
        # 모든 플랫폼 확인 후 "소설"만 있으면 그것 사용
        if fallback_result:
            print(f"  [최종선택] 다른 장르 없음, '소설' 사용")
            print()
            return fallback_result
        
        return None
    
    def _compare_and_select_genre(self, ridibooks_result: Dict, munpia_result: Dict, title: str) -> Dict:
        """리디북스와 문피아 결과를 비교하여 더 세분화된 장르 선택"""
        ridi_genre = ridibooks_result['genre']
        munpia_genre = munpia_result['genre']
        
        ridi_level = self.GENRE_SPECIFICITY.get(ridi_genre, 2)
        munpia_level = self.GENRE_SPECIFICITY.get(munpia_genre, 2)
        
        # 두 장르가 같으면 리디북스 우선 (우선순위가 높음)
        if ridi_genre == munpia_genre:
            print(f"  [장르 비교] 리디북스와 문피아 모두 '{ridi_genre}' → 리디북스 선택")
            return ridibooks_result
        
        # 더 세분화된 장르 선택
        if munpia_level > ridi_level:
            print(f"  [장르 비교] 리디북스 '{ridi_genre}' vs 문피아 '{munpia_genre}' → 문피아가 더 세분화됨")
            return munpia_result
        elif ridi_level > munpia_level:
            print(f"  [장르 비교] 리디북스 '{ridi_genre}' vs 문피아 '{munpia_genre}' → 리디북스가 더 세분화됨")
            return ridibooks_result
        else:
            # 세분화 레벨이 같으면 리디북스 우선
            print(f"  [장르 비교] 리디북스 '{ridi_genre}' vs 문피아 '{munpia_genre}' → 세분화 레벨 동일, 리디북스 선택")
            return ridibooks_result

    def _extract_from_snippets(self, text_items: List[Dict[str, str]], title: str, strategy) -> Optional[Dict[str, Any]]:
        """
        검색 결과 제목 및 스니펫 텍스트에서 플랫폼 정보와 장르를 2차 추출하는 폴백 메서드
        """
        if not text_items:
            return None

        # 플랫폼 식별 키워드 (우선순위 순)
        platform_keywords = [
            ('ridibooks', ['리디북스', '리디']),
            ('munpia', ['문피아']),
            ('naver_series', ['네이버시리즈', '네이버 시리즈', '시리즈']),
            ('kakao', ['카카오페이지', '카카오 페이지', '카카오']),
            ('novelpia', ['노벨피아']),
            ('joara', ['조아라']),
            ('novelnet', ['소설넷']),
            ('webtoonguide', ['웹툰가이드']),
            ('mrblue', ['미스터블루']),
            ('kyobo', ['교보문고']),
            ('yes24', ['yes24', '예스24']),
            ('aladin', ['알라딘']),
            ('qidian', ['치뎬', '치디엔', 'qidian', '起点']),
            ('jjwxc', ['진장', '진장문학성', 'jjwxc', '晋江']),
            ('baike', ['바이두', '바이두백과', 'baidu']),
            ('dcinside', ['디시인사이드', '디시', '선협갤', '무협갤', '장마갤', '장르소설']),
            ('arca', ['아카라이브', 'arca']),
            ('namu', ['나무위키']),
        ]

        # 장르 키워드 매핑 (긴 키워드 우선)
        genre_keyword_map = [
            ('현대판타지', '현판'), ('현대 판타지', '현판'), ('현판', '현판'),
            ('로맨스판타지', '로판'), ('로맨스 판타지', '로판'), ('로판', '로판'),
            ('퓨전판타지', '퓨판'), ('퓨전 판타지', '퓨판'), ('퓨판', '퓨판'),
            ('게임판타지', '겜판'), ('게임 판타지', '겜판'), ('겜판', '겜판'),
            ('대체역사', '역사'), ('대체 역사', '역사'), ('역사물', '역사'), ('역사', '역사'),
            ('스포츠물', '스포츠'), ('스포츠', '스포츠'),
            ('전통무협', '무협'), ('무협소설', '무협'), ('무협', '무협'),
            ('선협소설', '선협'), ('선협물', '선협'), ('선협', '선협'), ('수선', '선협'), ('수진', '선협'),
            ('언정소설', '언정'), ('언정물', '언정'), ('언정', '언정'),
            ('동방현환', '선협'), ('현환소설', '판타지'), ('현환', '판타지'),
            ('판타지소설', '판타지'), ('판타지', '판타지'),
            ('SF소설', 'SF'), ('SF', 'SF'),
            ('미스터리', '미스터리'), ('밀리터리', '밀리터리'),
            ('패러디', '패러디'), ('팬픽', '패러디'), ('동인', '패러디')
        ]

        import re
        clean_target_title = re.sub(r'[\s_.,!?:;\'"~，：！？、～·-]+', '', title).lower()
        snippet_stopwords = {
            '되지', '않는다', '절대', '나는', '내가', '나를', '그녀', '우리', '당신',
            '에서', '으로', '하고', '하는', '되는', '되었다', '됐다', '합니다', '했다',
            '소설', '웹소설', '세계', '세상', '최강', '천재', '이야기', '시작', '모든'
        }
        subparts = [
            p.strip().lower()
            for p in re.split(r'[\s_.,!?:;\'"~，：！？、～·-]+', title)
            if len(p.strip()) >= 2 and p.strip().lower() not in snippet_stopwords
        ]

        # 플랫폼별 도메인 매핑 (타 플랫폼 URL을 리디북스로 오표기하는 버그 방지)
        platform_domain_map = {
            'ridibooks': ['ridibooks.com/books/'],
            'munpia': ['munpia.com'],
            'naver_series': ['series.naver.com', 'novel.naver.com'],
            'kakao': ['page.kakao.com'],
            'novelpia': ['novelpia.com/novel/'],
            'joara': ['joara.com/book/'],
            'novelnet': ['ssn.so/novel/', 'novelnet'],
            'webtoonguide': ['webtoonguide'],
            'mrblue': ['mrblue.com'],
            'kyobo': ['kyobobook.co.kr'],
            'yes24': ['yes24.com'],
            'aladin': ['aladin.co.kr'],
            'qidian': ['qidian.com'],
            'jjwxc': ['jjwxc.net', 'jjwxc.com'],
            'baike': ['baike.baidu.com'],
            'dcinside': ['dcinside.com'],
            'arca': ['arca.live'],
            'namu': ['namu.wiki'],
        }

        for platform_key, kw_list in platform_keywords:
            own_domains = platform_domain_map.get(platform_key, [])
            for item in text_items:
                item_title = item.get('title', '')
                item_snippet = item.get('snippet', '')
                item_url = item.get('url', '')
                full_text = f"{item_title} {item_snippet}"
                
                clean_text = re.sub(r'<[^>]+>', '', full_text)
                if len(clean_text) > 800:
                    continue
                # 플랫폼 일반 소개/홈페이지/AI 요약 노이즈 차단
                if any(noise in clean_text for noise in ('운영하는 대한민국 웹소설 플랫폼', '웹소설 플랫폼으로', '출처 정보 AI 생성')):
                    continue
                clean_item_text = re.sub(r'[\s_.,!?:;\'"~，：！？、～·-]+', '', clean_text).lower()

                # [Fix] 스니펫 유효성 검증:
                # 긴 제목은 전체 제목 포함 또는 핵심 어절 2개 이상 일치 필수 (단일 일반어 오탐 차단)
                matched_sps = [sp for sp in subparts if sp in clean_item_text]
                if len(subparts) >= 2:
                    title_matches = (len(clean_target_title) >= 2 and clean_target_title in clean_item_text) or len(matched_sps) >= 2
                else:
                    title_matches = (len(clean_target_title) >= 2 and clean_target_title in clean_item_text) or bool(matched_sps)
                if not title_matches:
                    continue
                
                # 2. 플랫폼 식별 (해당 플랫폼 자체 도메인 또는 해당 플랫폼 키워드가 일치할 때만)
                has_platform_url = any(dom in item_url for dom in own_domains)
                has_platform_kw = any(kw in clean_text for kw in kw_list)
                if not (has_platform_url or has_platform_kw):
                    continue

                # 나무위키(namu.wiki)는 문화재·역사·인물 등 비소설 문서 오매칭 방지를 위해 소설 문맥 필수
                if platform_key == 'namu':
                    if not any(nk in clean_text for nk in (
                        '웹소설', '소설', '연재', '작가', '라이트노벨', '라노벨',
                        '문피아', '노벨피아', '조아라', '카카오페이지', '네이버시리즈', '리디북스', '치뎬', '진장'
                    )):
                        continue

                # 디시인사이드 등 커뮤니티 갤러리명('무협갤', '선협갤' 등) 자체가 장르 키워드로 오탐되는 현상 차단
                genre_search_text = re.sub(
                    r'(?:무협|선협|판타지|현판|로판|대체역사|역사|장르소설|장마|웹소설|라이트노벨|라노벨|패러디)\s*(?:마이너\s*)?갤(?:러리)?',
                    ' ',
                    clean_text
                )
                
                if has_platform_kw or has_platform_url:
                    for g_kw, target_g in genre_keyword_map:
                        if g_kw in genre_search_text:
                            mapped_genre = self.genre_mapping.get(target_g, target_g)
                            remapped = self._remap_genre_by_keywords(mapped_genre, title)
                            
                            platform_name = kw_list[0]
                            self._log(f"  [스니펫 분석 성공] 검색 스니펫에서 '{platform_name}' 플랫폼의 '{remapped}' 장르 추출")
                            return {
                                'genre': remapped,
                                'confidence': 0.85,
                                'source': f'{platform_name}_snippet',
                                'snippet': clean_text[:200],
                                'url': item_url
                            }
        return None
    
    def _get_platform_key(self, platform_name: str) -> str:
        """플랫폼 이름 → 키 변환"""
        mapping = {
            '리디북스': 'ridibooks',
            '문피아': 'munpia',
            '노벨피아': 'novelpia',
            '조아라': 'joara',
            '네이버시리즈': 'naver_series',
            '카카오페이지': 'kakao',
            '소설넷': 'novelnet',
            '치뎬': 'qidian',
            '진장문학성': 'jjwxc',
            '바이두백과': 'baike',
            '소설가가되자': 'syosetu',
            '카쿠요무': 'kakuyomu',
            '웹툰가이드': 'webtoonguide',
            '미스터블루': 'mrblue',
            'YES24': 'yes24',
            '교보문고': 'kyobo',
            '알라딘': 'aladin'
        }
        return mapping.get(platform_name, platform_name.lower())
    
    def _remap_genre_by_keywords(self, genre: str, title: str) -> str:
        """제목 키워드를 기반으로 장르 재매핑 (엄격한 조건)"""
        if not genre or not title:
            return genre
        
        title_lower = title.lower()
        title_no_space = title_lower.replace(' ', '')
        
        for target_genre, config in self.remapping_keywords.items():
            keywords = config['keywords']
            exclude_keywords = config['exclude']
            from_genres = config.get('from_genres', [])
            min_keywords = config.get('min_keywords', 1)  # 최소 키워드 개수
            
            # 현재 장르가 재매핑 대상이 아니면 스킵
            if from_genres and genre not in from_genres:
                continue
            
            # 제외 키워드가 있으면 스킵
            if any(exclude.lower() in title_lower for exclude in exclude_keywords):
                continue
            
            # 매칭된 키워드 개수 세기
            matched_count = 0
            for keyword in keywords:
                keyword_lower = keyword.lower()
                keyword_no_space = keyword_lower.replace(' ', '')
                
                if keyword_lower in title_lower or keyword_no_space in title_no_space:
                    matched_count += 1
            
            # 최소 키워드 개수 이상이면 재매핑
            if matched_count >= min_keywords:
                if genre != target_genre:
                    return target_genre
        
        return genre
    
    def get_cache_stats(self) -> Dict[str, Any]:
        """캐시 통계 반환"""
        total = len(self.search_cache)
        success = sum(1 for v in self.search_cache.values() if v.get('genre'))
        failed = total - success
        
        return {
            'total': total,
            'success': success,
            'failed': failed,
            'hit_rate': success / total if total > 0 else 0
        }
    
    def clear_cache(self):
        """캐시 초기화"""
        self.search_cache.clear()


# 테스트
if __name__ == "__main__":
    extractor = NaverGenreExtractorV4()
    
    test_titles = [
        "그 고아가 가디언이라고",
        "나만 아는 히든 엔딩",
    ]
    
    for title in test_titles:
        print("="*80)
        print(f"테스트: {title}")
        print("="*80)
        
        result = extractor.extract_genre_from_title(title)
        
        print()
        print(f"결과: {result['genre']} ({result['confidence']:.0%}, {result['source']})")
        print()
