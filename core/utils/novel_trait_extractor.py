"""
==============================================================================
파일: core/utils/novel_trait_extractor.py
역할 및 목적:
    소설의 세부 서브 특징 키워드(사합원, 연대물, 공간, 농촌, 시스템, 빙의 등)를 감지하고,
    메인 장르(선협, 언정, 현판 등)와 결합하여 다중 태그 형식(예: [언정, 궁투, 빙의])을 구성하는 특성 분석 모듈.
주요 구성 요소:
    - extract_traits(): 텍스트/스니펫/제목에서 특징 키워드 목록 추출
    - combine_genre_with_traits(): 메인 장르와 세부 특성을 결합하여 최종 장르 태그 문자열 생성
    - TRAIT_PATTERNS: 특성 감지 정규식 패턴 및 우선순위 테이블
상호 연관 관계 및 의존성:
    - Caller: core.adapters.genre_classifier_adapter, core.adapters.filename_normalizer_adapter, tests.*
    - Callee: re
수정 시 주의사항:
    - 메인 장르와 결합 시 최대 허용 키워드 개수(메인 1개 + 특징 최대 2개) 제약을 준수해야 합니다.
==============================================================================
"""
import re
from typing import List, Tuple, Optional, Set

# 표준 메인 장르 목록
PRIMARY_GENRES = {
    "현판", "퓨판", "무협", "로판", "로맨스", "겜판", "판타지",
    "역사", "선협", "언정", "스포츠", "소설", "패러디", "현대",
    "공포", "미스터리", "밀리터리"
}

# 특징 키워드 정의 (우선순위 순서대로 배열)
TRAIT_PATTERNS: List[Tuple[str, List[str]]] = [
    # 0. 사합원 / 시스템 / 여주 / 하렘 (사용자 명시 핵심 키워드 축)
    ("사합원", [r"사합원", r"4합원", r"四合院"]),
    ("시스템", [
        r"시스템", r"계통", r"系統", r"系统", r"치트", r"출석\s*체크", r"상태창", r"퀘스트",
        r"스킬", r"패널", r"로그인", r"유희모조", r"게임모드",
        r"모의기", r"模拟器", r"시뮬레이터", r"인생시뮬", r"인생모의", r"골드핑거", r"金手指",
        r"사인", r"签到", r"역습계통", r"개시", r"반파", r"당신탐", r"금리처", r"锦鲤",
        r"수많은\s*세계.*시작", r"쉐임리스부터\s*시작한다", r"诸天从.*开始"
    ]),
    ("여주", [r"여주물", r"여주", r"녀주물", r"녀주", r"여제", r"녀제", r"여성주인공", r"여주인공", r"女主"]),
    ("하렘", [r"하렘", r"역하렘", r"后宫", r"여검선", r"녀검선", r"포감종신"]),
    ("남주", [r"남주물", r"남주", r"남성주인공", r"남주인공", r"男主"]),
    # 1. 연대물 (60~90년대, 칠령, 지청 등)
    ("연대물", [
        r"연대물", r"연대문", r"연대", r"년대물", r"년대문", r"년대", r"60년대", r"70년대", r"80년대", r"90년대",
        r"육령", r"칠령", r"칠영", r"팔령", r"팔영", r"구령", r"구영",
        r"1960", r"1970", r"1980", r"1990", r"지청", r"年代", r"六零", r"七零", r"八零", r"九零", r"知青"
    ]),
    # 2. 공간 (수신공간, 공간물자)
    ("공간", [r"공간물자", r"수신공간", r"차원공간", r"공간물", r"공간", r"유공간", r"随身空间", r"空间"]),
    # 3. 농촌 (농가, 농문, 귀농) — '종전'은 한국어 일반어(終戰/從前) 오탐이 심해 제외
    ("농촌", [r"농촌", r"농가복매", r"농가", r"농문", r"농사", r"귀농", r"农家", r"农门", r"种田"]),
    # 4. 종말 / 말세
    ("종말", [r"종말", r"무한열차", r"아포칼립스", r"멸망", r"재앙"]),
    ("말세", [r"말세", r"말일", r"末世", r"末日", r"도계시", r"상시", r"丧尸"]),
    # 5. 책빙의 / 빙의
    ("책빙의", [r"책빙의", r"소설빙의", r"책\s*속", r"소설\s*속", r"천서후", r"천서", r"穿书", r"穿書"]),
    ("빙의", [r"빙의물", r"빙의", r"악역", r"천월", r"당태의", r"穿越", r"附身"]),
    # 6. 궁투 / 궁정
    ("궁투", [r"궁투극", r"궁투", r"후궁", r"택투", r"궁녀", r"적녀", r"서녀", r"계방", r"계실", r"귀첩", r"외실", r"宫斗", r"后宫", r"宅斗", r"嫡女", r"庶女", r"继房", r"继室"]),
    ("궁정", [r"궁정", r"궁궐", r"황궁", r"왕궁", r"조정", r"귀비", r"황후", r"귀인", r"태의", r"본궁", r"소화", r"군성귀위자", r"宫廷", r"皇宫", r"皇后", r"贵妃", r"贵人"]),
    # 7. 재테크
    ("재테크", [r"재테크", r"주식", r"투자", r"재벌", r"건물주", r"자산", r"창업", r"돈벌기", r"경영", r"초시", r"마트", r"가가1990", r"1990", r"致富", r"炒股"]),
    # 9. 가족
    ("가족", [r"복보유량전", r"단총소내포", r"단총", r"복보", r"소내포", r"복처", r"가족물", r"육아물", r"가족", r"육아", r"团宠", r"育儿"]),
    # 10. 이세계
    ("이세계", [r"이세계", r"이계", r"차원", r"이차원", r"异界", r"异세계"]),
    # 10.5 SF / 사이버펑크 & 괴담
    ("사이버펑크", [r"사이버펑크", r"사펑", r"cyberpunk", r"해커", r"인공지능", r"안드로이드", r"새박(?!붕극)", r"赛博"]),
    ("괴담", [r"괴담", r"괴이", r"규칙\s*괴담", r"나폴리탄", r"怪谈", r"诡异", r"황혼분계", r"은비사각"]),
    # 11. 군사 / 첩보
    ("군사", [
        r"군사", r"군대",
        r"(?<!반도체\s)(?<!반도체)(?<!상업\s)(?<!상업)(?<!쩐의\s)(?<!입시\s)(?<!취업\s)(?<!무역\s)(?<!총선\s)(?<!대선\s)전쟁",
        r"밀리터리", r"장군", r"제국", r"전함", r"서난종명", r"军事", r"军旅"
    ]),
    ("첩보", [r"첩보", r"스파이", r"공작원", r"암살자", r"특수요원", r"국정원", r"서난종명", r"諜報", r"谍报", r"特工"]),
    # 12. 감성 / 분위기
    ("로맨스", [r"로맨스", r"련애유희", r"련애", r"연애", r"사랑", r"순정", r"恋爱", r"甜宠"]),
    ("코미디", [r"코미디", r"개그", r"유머", r"웃긴", r"해학", r"련애유희", r"첨도", r"첨부", r"搞笑", r"爆笑"]),
    ("힐링", [r"힐링", r"치유", r"소소한", r"따뜻한", r"청천일자", r"청천", r"治愈"]),
    ("일상", [r"일상물", r"일상", r"평범적청천일자", r"청천일자", r"日常"]),
    # 13. 패러디 상세 소재
    ("드래곤볼", [r"드래곤볼", r"손오공", r"베지터", r"초사이어인", r"카카로트", r"나메크"]),
    ("원피스", [r"원피스", r"루피", r"조로", r"해적왕", r"마리조아", r"천룡인", r"해군본부", r"록스해적단"]),
    ("나루토", [r"나루토", r"사스케", r"닌자", r"나뭇잎마을", r"구미의\s*밤", r"호카게", r"목엽", r"木叶", r"인계", r"忍界"]),
    ("투라대륙", [r"두라", r"투라", r"투라대륙", r"斗罗", r"혼환", r"魂环"]),
    ("블리치", [r"블리치", r"참백도", r"사신생활", r"사신은\s*순애", r"호로", r"웨코문드", r"이치고"]),
    ("해리포터", [r"해리포터", r"호그와트", r"볼드모트"]),
    ("포켓몬스터", [r"포켓몬스터"]),
    ("포켓몬", [r"포켓몬", r"피카츄", r"몬스터볼"]),
    ("명탐정 코난", [r"명탐정\s*코난", r"코난", r"쿠도\s*신이치", r"남도일", r"검은\s*조직"]),
    ("주술회전", [r"주술회전", r"고죠\s*사토루", r"이타도리", r"스쿠나"]),
    ("귀멸의 칼날", [r"귀멸의\s*칼날", r"귀칼", r"탄지로", r"네즈코"]),
    ("마블", [r"마블", r"어벤[져저]스", r"아이언맨", r"캡틴\s*아메리카", r"marvel"]),
    ("완미세계", [r"완미세계", r"완미세계지", r"完美世界"]),
    ("붕괴 스타레일", [
        r"붕괴\s*[:\-·]?\s*스타레일", r"붕괴스타레일", r"스타레일", r"星穹铁道", r"星铁"
    ]),
    ("신비의 제왕", [
        r"신비의\s*제왕", r"궤비지주", r"诡秘之主", r"치신세계", r"致新세계", r"致新世界",
        r"흑황제", r"黑皇帝", r"시간을\s*가르는\s*나의\s*정체성",
        r"아몬", r"클레인", r"타로회"
    ]),
    ("삼국지", [
        r"삼국지", r"삼국", r"촉한", r"조조", r"유비", r"제갈량", r"여포", r"관우", r"장비", r"동탁", r"三国", r"蜀汉"
    ]),
    ("왕좌의 게임", [r"왕좌의\s*게임", r"아에곤", r"웨스테로스", r"권유[：:]"]),
    ("미드", [
        r"미드", r"미국\s*드라마", r"쉐임리스", r"shameless", r"브레이킹\s*배드", r"워킹데드"
    ]),
    ("워해머", [r"워해머", r"warhammer", r"스페이스\s*마린", r"황제폐하"]),
    ("원신", [r"원신", r"티바트", r"푸리나", r"페이몬", r"原神"]),
    ("던만추", [r"던만추", r"헤스티아", r"벨\s*크라넬", r"오라리오"]),
    ("테니스의 왕자", [r"테니스의\s*왕자", r"테니스의왕자", r"에치젠\s*료마"]),
    ("엘든링", [r"엘든링", r"elden\s*ring", r"틈새의\s*땅", r"빛바랜\s*자", r"트라이나"]),
    ("뱅드림", [r"뱅드림", r"bang\s*dream"]),
    ("블랙클로버", [r"블랙클로버", r"아스타"]),
    ("서유기", [r"서유기", r"제천대성"]),
    ("실력지상주의", [r"실력지상주의", r"어서오세요\s*실력지상주의", r"아야노코지"]),
    ("어과초", [r"어과초", r"초전자포", r"어마금", r"미사카\s*미코토"]),
    ("오버로드", [r"오버로드", r"아인즈", r"나자릭"]),
    ("이누야샤", [r"이누야샤", r"사혼의\s*구슬", r"셋쇼마루"]),
    ("이토준지", [r"이토준지", r"토미에", r"소이치"]),
    ("캄피오네", [r"캄피오네"]),
    ("타입문", [r"타입문", r"type-?moon", r"(?<!로열)(?<![가-힣])페이트(?![가-힣])", r"(?<![a-zA-Z])fate(?![a-zA-Z])", r"성배전쟁"]),
    ("페어리테일", [r"페어리테일", r"fairy\s*tail", r"나츠"]),
    ("몬스터 헌터", [r"몬스터\s*헌터", r"몬헌", r"괴렵", r"리오레우스", r"怪猎", r"monster\s*hunter"]),
    ("모던패밀리", [r"모던패밀리", r"modern\s*family"]),
    ("레지던트이블", [r"레지던트\s*이블", r"바이오\s*하자드", r"resident\s*evil"]),
    ("짱구는 못말려", [r"짱구는\s*못말려", r"납필소신", r"蜡笔小新"]),
    ("사키", [r"(?<![가-힣])사키(?![가-힣])"]),
    ("투파창궁", [r"투파창궁", r"두파창궁", r"斗破苍穹"]),
    ("봇치 더 록", [r"봇치\s*더\s*록", r"봇치더록", r"외톨이\s*더\s*록", r"孤独摇滚"]),
    ("종합", [
        r"(?<![가-힣])종합(?![가-힣])", r"종합물", r"종합\s*패러디",
        r"크로스\s*오버", r"crossover", r"쭝허",
        r"综漫", r"综影视", r"综武侠", r"综合", r"综"
    ]),
    ("다중", [
        r"(?<![가-힣])다중(?![가-힣])", r"다중물", r"다중\s*패러디",
        r"다중\s*크로스\s*오버", r"다중\s*차원", r"데스스트록",
        r"多重", r"多重穿越", r"多世界", r"多重同人"
    ]),
    # 14. 기타 세부 특징
    ("학원", [r"학원", r"아카데미", r"학교", r"学院", r"学园"]),
    ("생존", [r"생존물", r"생존자", r"살아남기", r"아포칼립스\s*생존", r"生存"]),
    ("착각", [r"착각물", r"착각"]),
    ("방송", [r"방송", r"스트리머", r"BJ", r"유튜버", r"인플루언서", r"直播"]),
    ("헌터", [r"헌터", r"게이트", r"마수"]),
    ("던전", [r"던전", r"미궁"]),
    ("요리", [r"요리(?!이치)", r"쉐프", r"셰프", r"식당", r"미식", r"美食", r"厨神"]),
]

# 장르 별칭 및 정규화 매핑
GENRE_ALIAS_MAP = {
    "현대판타지": "현판", "현대 판타지": "현판", "현판": "현판",
    "퓨전판타지": "퓨판", "퓨전 판타지": "퓨판", "퓨판": "퓨판",
    "게임판타지": "겜판", "게임 판타지": "겜판", "겜판": "겜판",
    "로맨스판타지": "로판", "로맨스 판타지": "로판", "로판": "로판",
    "로맨스": "로맨스", "순정": "로맨스",
    "퓨전무협": "무협", "퓨전 무협": "무협", "신무협": "무협", "전통무협": "무협", "전통 무협": "무협", "무협": "무협",
    "판타지": "판타지", "선협": "선협", "언정": "언정", "스포츠": "스포츠",
    "패러디": "패러디", "역사": "역사", "대체역사": "역사", "퓨전역판": "역사", "역판": "역사", "SF": "퓨판", "SF판타지": "퓨판", "공상과학": "퓨판", "공포": "공포", "호러": "공포",
    "미스터리": "미스터리", "밀리터리": "밀리터리", "현대": "현대"
}

# 첨언 노이즈 단어
ANNOTATION_NOISE_WORDS = {
    "ai번역", "ai 번역", "기계번역", "기계 번역", "손번역", "번역",
    "txt", "텍본", "소설", "웹소설", "완결", "완", "完", "19금", "15금", "19n", "19N", "19禁",
    "개정판", "완전판", "합본", "스캔", "단행본", "텍스트", "연재", "련재"
}

# 패러디 대표 작품/소재 매핑
PARODY_FANDOM_MAP = {
    "해리포터": "해리포터", "호그와트": "해리포터", "곽격옥자": "해리포터",
    "나루토": "나루토", "사스케": "나루토", "목엽": "나루토", "우치하": "나루토", "사륜안": "나루토", "코노하": "나루토", "화영": "나루토",
    "원피스": "원피스", "루피": "원피스", "갓 밸리": "원피스", "그랜드 라인": "원피스", "록스해적단": "원피스",
    "드래곤볼": "드래곤볼", "손오공": "드래곤볼", "초사이어인": "드래곤볼",
    "포켓몬스터": "포켓몬스터", "보가몽": "포켓몬스터",
    "포켓몬": "포켓몬", "피카츄": "포켓몬",
    "명탐정코난": "명탐정 코난", "명탐정 코난": "명탐정 코난", "코난": "명탐정 코난", "커쉐": "명탐정 코난",
    "주술회전": "주술회전", "주술 회전": "주술회전",
    "귀멸의칼날": "귀멸의 칼날", "귀멸의 칼날": "귀멸의 칼날", "귀칼": "귀멸의 칼날", "귀멸": "귀멸의 칼날",
    "헌터x헌터": "헌터x헌터", "헌터X헌터": "헌터x헌터", "헌터헌터": "헌터x헌터",
    "블리치": "블리치",
    "투라대륙": "투라대륙", "두라": "투라대륙", "투라": "투라대륙",
    "마블": "마블", "어벤져스": "마블", "어벤저스": "마블", "아이언맨": "마블", "만위": "마블",
    "완미세계": "완미세계", "완미세계지": "완미세계",
    "붕괴: 스타레일": "붕괴 스타레일", "붕괴:스타레일": "붕괴 스타레일",
    "붕괴-스타레일": "붕괴 스타레일", "붕괴스타레일": "붕괴 스타레일",
    "붕괴 스타레일": "붕괴 스타레일", "스타레일": "붕괴 스타레일",
    "붕괴": "붕괴",
    "워해머": "워해머", "워헤머": "워해머", "워해머40k": "워해머", "워해머 40k": "워해머",
    "원신": "원신", "티바트": "원신",
    "던만추": "던만추",
    "테니스의 왕자": "테니스의 왕자", "테니스의왕자": "테니스의 왕자",
    "엘든링": "엘든링",
    "뱅드림": "뱅드림",
    "블랙클로버": "블랙클로버",
    "서유기": "서유기",
    "실력지상주의": "실력지상주의", "실지주": "실력지상주의", "어서오세요 실력지상주의 교실에": "실력지상주의",
    "어과초": "어과초", "어마금": "어과초", "금서": "금서",
    "오버로드": "오버로드",
    "이누야샤": "이누야샤",
    "이토준지": "이토준지",
    "캄피오네": "캄피오네",
    "타입문": "타입문", "페이트": "타입문",
    "페어리테일": "페어리테일", "페어리 테일": "페어리테일",
    "몬스터 헌터": "몬스터 헌터", "몬스터헌터": "몬스터 헌터", "몬헌": "몬스터 헌터", "괴렵": "몬스터 헌터",
    "모던패밀리": "모던패밀리",
    "신비의제왕": "신비의 제왕", "신비의 제왕": "신비의 제왕", "궤비": "신비의 제왕", "신비": "신비의 제왕",
    "원펀맨": "원펀맨",
    "우마무스메": "우마무스메",
    "탄서성공": "탄서성공",
    "왕좌의 게임": "왕좌의 게임", "권유": "왕좌의 게임",
    "반지의 제왕": "반지의 제왕",
    "다이아몬드 A": "다이아몬드 A", "다이아몬드A": "다이아몬드 A",
    "건담": "건담",
    "소녀전선": "소녀전선",
    "명일방주": "명일방주",
    "홍루몽": "홍루몽",
    "크로우즈": "크로우즈",
    "천룡팔부": "천룡팔부",
    "동방": "동방",
    "LOL": "LOL", "lol": "LOL",
    "학사신공": "학사신공",
    "레지던트이블": "레지던트이블", "레지던트 이블": "레지던트이블", "바이오하자드": "레지던트이블",
    "짱구는 못말려": "짱구는 못말려", "짱구는못말려": "짱구는 못말려", "납필소신": "짱구는 못말려",
    "사키": "사키",
    "투파창궁": "투파창궁", "두파창궁": "투파창궁",
    "봇치 더 록": "봇치 더 록", "봇치더록": "봇치 더 록", "외톨이 더 록": "봇치 더 록",
}


class NovelTraitExtractor:
    """소설 특징 키워드 추출기"""

    @classmethod
    def extract_from_annotations(cls, raw_name: str) -> Optional[str]:
        """
        파일명의 앞 접두사 태그([...]) 또는 뒤 첨언(#해시태그, (...))에서 장르 및 특성을 추출합니다.
        웹 검색보다 우선하여 장르 태그(예: '패러디, 해리포터', '언정, 연대물', '패러디, 나루토, 시스템')를 확정합니다.
        
        예)
        - '아도성곽격옥자교수료, 계통재래 1-267 完 (AI번역) #패러디 #해리포터.txt' -> '패러디, 해리포터'
        - '가남：개국절호명미，와저주창 1-740 完 (AI번역) #패러디 #명탐정 코난.txt' -> '패러디, 명탐정 코난'
        - '[언정][AI번역] 중생낭자전 1~1466(완).txt' -> '언정'
        - '[언정][AI번역][연대] 중생낭자재종전 1~1466(완).txt' -> '언정, 연대물'
        - '[나루토패러디 시스템 AI번역] 푸른 용 1-633 완결.txt' -> '패러디, 나루토, 시스템'
        """
        if not raw_name:
            return None

        # 확장자 제거
        name = re.sub(r'\.[a-zA-Z0-9]{1,10}$', '', raw_name).strip()

        # (0) 파일명 선두 '로판[저자]...' -> 로판, '로19[저자]...'/'로[저자]...' -> 로맨스
        # 단, BL/BL19는 별도 장르 강제하지 않음
        prefix_genre_match = re.match(r'^(로판19|로판|로19|로)\s*\[[^\]]+\]', name)
        if prefix_genre_match:
            prefix_g = prefix_genre_match.group(1)
            return "로판" if prefix_g.startswith("로판") else "로맨스"

        # (0.5) 파일명 선두 '삼국지_' 접두사는 본문헤더 오분류(무협 등) 방지 및 역사/삼국지 확정
        if re.match(r'^\s*삼국지_', name):
            return "역사, 삼국지"

        # 1. 태그/첨언 후보군 추출
        # (1) 해시태그 (다중 단어로 구성된 #명탐정 코난, #붕괴-스타레일 등 지원, 수치/완결 마커는 제외)
        hashtags = [
            m.strip() for m in re.findall(
                r'#([가-힣a-zA-Z0-9_:\-·]+(?:\s+(?!\d+|완결?|完|외전|후기|에필)[가-힣a-zA-Z0-9_:\-·]+)*)',
                name
            ) if m.strip()
        ]
        
        # (2) 대괄호 태그 (전각 대괄호 지원)
        brackets = re.findall(r'[\[【［]([^\]】］\}]+)[\]】］\}]', name)
        
        # (3) 소괄호 태그 (단순 숫자 범위, 완결 마커, 원문 한자 제목 제외, 전각 소괄호 지원)
        parens = re.findall(r'[\(（]([^\)）]+)[\)）]', name)
        valid_parens = []
        for p in parens:
            p_strip = p.strip()
            if re.match(r'^(?:\d+[\s\-~_]+\d+|\d+[화권부편회장]?|완결?|完|외전.*)$', p_strip):
                continue
            # 원문 한자 제목(2글자 이상의 CJK)이 포함된 괄호는 해외 원문이므로 첨언 장르 태그로 취급하지 않음
            if re.search(r'[\u4e00-\u9fff\u3400-\u4dbf]{2,}', p_strip):
                continue
            valid_parens.append(p_strip)

        candidate_sources = brackets + valid_parens + hashtags
        if not candidate_sources:
            return None

        # 2. 토큰 분해 및 정리
        tokens: List[str] = []
        explicit_bracket_tokens = []
        for b in brackets:
            if any(sep in b for sep in [',', '/', '·', '・']):
                for t in re.split(r'[,/·・]+', b):
                    t_strip = t.strip()
                    if t_strip:
                        explicit_bracket_tokens.append(t_strip)
            elif ' ' not in b.strip():
                explicit_bracket_tokens.append(b.strip())

        for source in candidate_sources:
            # 먼저 쉼표, 슬래시, 가운데 점(·, ・)으로 1차 분리
            comma_parts = re.split(r'[,/·・]+', source)
            for cp in comma_parts:
                cp_strip = cp.strip()
                if not cp_strip:
                    continue
                # 복합어(예: "명탐정 코난", "해리 포터", "붕괴 스타레일", "~패러디")가 매핑에 직접 존재하면 단일 토큰으로 보존
                if (cp_strip in PARODY_FANDOM_MAP or 
                    cp_strip in GENRE_ALIAS_MAP or 
                    cp_strip.endswith("패러디") or
                    any(cp_strip == trait_name or any(re.fullmatch(pat, cp_strip, re.IGNORECASE) for pat in patterns) for trait_name, patterns in TRAIT_PATTERNS)):
                    tokens.append(cp_strip)
                elif cp_strip in explicit_bracket_tokens:
                    # 쉼표 구분 대괄호 또는 단일 대괄호 태그는 사용자가 직접 지정한 태그이므로 공백으로 분해하지 않고 그대로 유지 (예: "세계관 교체", "탄서성공", "감정안", "배우물")
                    tokens.append(cp_strip)
                else:
                    # 공백으로 추가 분해
                    parts = re.split(r'\s+', cp_strip)
                    for part in parts:
                        cleaned = part.strip()
                        if cleaned:
                            tokens.append(cleaned)

        primary_genre: Optional[str] = None
        extracted_traits: List[str] = []

        def add_trait(t: str):
            if t and t not in extracted_traits:
                extracted_traits.append(t)

        for token in tokens:
            token_lower = token.lower()
            # 노이즈 단어 건너뛰기
            if token_lower in ANNOTATION_NOISE_WORDS:
                continue
            if re.match(r'^(?:\d+.*|[Aa][Ii]번역|번역.*)$', token):
                continue

            # (A-0) 특수 복합 태그 정규화
            if token in ["다중패러디", "다중 패러디"]:
                primary_genre = "패러디"
                add_trait("다중")
                continue
            if token in ["미드패러디", "미드 패러디"]:
                primary_genre = "패러디"
                add_trait("미드")
                continue
            if token == "패러디 블리치":
                primary_genre = "패러디"
                add_trait("블리치")
                continue
            if token == "붕괴 스타레일 및 다중":
                add_trait("붕괴 스타레일")
                add_trait("다중")
                continue
            if token == "현판 하렘":
                if not primary_genre:
                    primary_genre = "현판"
                add_trait("하렘")
                continue

            # (A) 복합어 확인 1: ~패러디 (예: "나루토패러디" -> 주 장르: 패러디, 특성: 나루토)
            if "패러디" in token and token != "패러디":
                primary_genre = "패러디"
                prefix = token.replace("패러디", "").strip()
                if prefix:
                    norm_prefix = PARODY_FANDOM_MAP.get(prefix, prefix)
                    add_trait(norm_prefix)
                continue

            # (B) 복합어 확인 2: 주 장르 (예: 현대판타지, 퓨전판타지, 언정 등)
            if token in GENRE_ALIAS_MAP:
                if not primary_genre:
                    primary_genre = GENRE_ALIAS_MAP[token]
                elif token in explicit_bracket_tokens:
                    add_trait(token)
                continue

            # (C) 팬덤 키워드인 경우 (해리포터, 나루토, 붕괴 스타레일 등) -> 해당 팬덤 특성 추가
            if token in PARODY_FANDOM_MAP:
                add_trait(PARODY_FANDOM_MAP[token])
                continue

            # (C.5) 남주 토큰인 경우: 하렘과 남주 동시 특성 부여
            if re.fullmatch(r"남주물|남주|남성주인공|남주인공|男主", token, re.IGNORECASE) or token == "남주":
                add_trait("하렘")
                add_trait("남주")
                continue

            # (D) 특성 패턴 매핑 (TRAIT_PATTERNS 순회)
            matched_trait = None
            for trait_name, patterns in TRAIT_PATTERNS:
                for pat in patterns:
                    if re.fullmatch(pat, token, re.IGNORECASE) or token == trait_name:
                        matched_trait = trait_name
                        break
                if matched_trait:
                    break

            if matched_trait:
                add_trait(matched_trait)
            else:
                # 특별 매핑: '연대' -> '연대물'
                if token in ["연대", "연대물", "칠령", "팔령", "구령"]:
                    add_trait("연대물")
                elif len(token) >= 2 and not token.isdigit():
                    is_parody_ctx = (
                        primary_genre == "패러디" or 
                        any(t in ["패러디"] or "패러디" in t for t in tokens) or
                        any(h in ["패러디"] or "패러디" in h for h in hashtags)
                    )
                    # 대괄호 태그는 사용자가 명시한 특성이므로 보존, 패러디 맥락 해시태그도 보존
                    if token in explicit_bracket_tokens or (is_parody_ctx and token in hashtags):
                        add_trait(token)
                    else:
                        # 만약 장르명이 내포되어 있다면
                        for g_key, g_val in GENRE_ALIAS_MAP.items():
                            if g_key in token:
                                if not primary_genre:
                                    primary_genre = g_val
                                break

        # 만약 패러디 관련 특성이 있는데 primary_genre가 없다면 패러디로 설정
        if not primary_genre:
            for t in extracted_traits:
                if t in PARODY_FANDOM_MAP.values() or t in ["종합", "다중"]:
                    primary_genre = "패러디"
                    break

        # 만약 괴담 특성이 있는데 primary_genre가 없다면 공포로 설정 ('공포, 괴담')
        if not primary_genre:
            if "괴담" in extracted_traits:
                primary_genre = "공포"

        # 만약 말세/종말 관련 특성이 있는데 primary_genre가 없다면 퓨판으로 설정
        if not primary_genre:
            for t in extracted_traits:
                if t in ["말세", "종말"]:
                    primary_genre = "퓨판"
                    break

        # 만약 사합원 특성이 있는데 primary_genre가 없다면 현판으로 설정
        if not primary_genre:
            if "사합원" in extracted_traits:
                primary_genre = "현판"

        # 만약 궁투/궁정 특성이 있는데 primary_genre가 없다면 언정으로 설정
        if not primary_genre:
            if "궁투" in extracted_traits or "궁정" in extracted_traits:
                primary_genre = "언정"

        # 만약 연대물 특성이 있는데 primary_genre가 없다면
        if not primary_genre:
            if "연대물" in extracted_traits:
                is_female = (
                    any(t in extracted_traits for t in ["로맨스", "여주", "남주", "가족", "힐링"]) or
                    any(re.search(r"로맨스|군혼|교처|낭자|여주|단총|복보|시집|작정", token) for token in tokens)
                )
                primary_genre = "언정" if is_female else "현판"

        # 신무협 -> 무협 정규화
        if primary_genre in ("신무협", "퓨전무협", "전통무협", "전통 무협"):
            primary_genre = "무협"

        # 시스템은 주 장르가 아니므로 primary_genre에서 제거하고 특성으로 전환
        if primary_genre == "시스템":
            primary_genre = None
            add_trait("시스템")

        # primary_genre가 식별되지 않았다면 None 반환 (웹 검색 등으로 위임)
        if not primary_genre:
            return None

        # primary_genre와 중복되는 특성 제거 (패러디는 팬덤 병합 후 내용 특징 2개까지 보존)
        final_traits = [t for t in extracted_traits if t != primary_genre]
        if not cls._is_parody_genre(primary_genre):
            final_traits = final_traits[:2]

        return cls.format_genre_tag(
            primary_genre=primary_genre,
            existing_keywords=final_traits
        )

    MULTI_PARODY_MARKERS: Set[str] = {
        "다중", "종합", "다중패러디", "종합패러디", "다중 패러디", "종합 패러디", "크로스오버",
        "다중세계관", "다중 세계관", "종합세계관", "종합 세계관", "다중차원", "다중 차원", "무한세계"
    }

    PARODY_FANDOM_NAMES: Set[str] = set(PARODY_FANDOM_MAP.values()) | {
        "LOL", "금서", "동방", "사펑", "실지주", "워헤머", "크로우즈", "홍루몽",
        "건담", "소녀전선", "원펀맨", "명일방주", "천룡팔부", "탄서성공", "학사신공",
        "포켓몬스터", "포켓몬", "삼국지", "워킹데드", "미드", "몬스터 헌터"
    }

    @classmethod
    def _is_parody_genre(cls, genre: str) -> bool:
        if not genre:
            return False
        g = genre.strip()
        return g == "패러디" or g.endswith(" 패러디") or g.endswith("패러디")

    @classmethod
    def _resolve_parody_primary_and_traits(
        cls,
        primary_genre: str,
        keywords: Optional[List[str]] = None,
        context_text: str = ""
    ) -> Tuple[str, List[str]]:
        """
        패러디 주 장르를 '<원작> 패러디' 또는 '다중 패러디'로 통합하고,
        원작/다중 마커를 제외한 순수 내용 특징 키워드만 반환.
        - 원작 0개: '패러디'
        - 원작 1개: '<원작> 패러디' (예: '나루토 패러디')
        - 원작 2개 이상 또는 다중/종합: '다중 패러디'
        """
        fandoms: List[str] = []
        is_multi = False
        content_traits: List[str] = []

        def add_fandom(name: str):
            norm = PARODY_FANDOM_MAP.get(name, PARODY_FANDOM_MAP.get(name.lower(), name))
            if norm in cls.MULTI_PARODY_MARKERS:
                nonlocal is_multi
                is_multi = True
                return
            # 포켓몬 / 포켓몬스터 중복 방지
            if norm == "포켓몬" and "포켓몬스터" in fandoms:
                return
            if norm == "포켓몬스터" and "포켓몬" in fandoms:
                fandoms[fandoms.index("포켓몬")] = "포켓몬스터"
                return
            if norm and norm not in fandoms:
                fandoms.append(norm)

        # 1. primary_genre 자체에 포함된 원작/다중 추출 (예: '나루토 패러디', '다중 패러디')
        g = primary_genre.strip()
        if g in ("다중 패러디", "종합 패러디", "다중패러디", "종합패러디"):
            is_multi = True
        elif g.endswith(" 패러디"):
            prefix = g[:-len(" 패러디")].strip()
            if prefix in cls.MULTI_PARODY_MARKERS:
                is_multi = True
            elif prefix:
                add_fandom(prefix)
        elif g != "패러디" and g.endswith("패러디"):
            prefix = g[:-len("패러디")].strip()
            if prefix in cls.MULTI_PARODY_MARKERS:
                is_multi = True
            elif prefix:
                add_fandom(prefix)

        # 2. 기존 키워드에서 원작/다중과 내용 특징 분리
        for kw in (keywords or []):
            t = kw.strip()
            if not t or t == "패러디":
                continue
            if t in cls.MULTI_PARODY_MARKERS:
                is_multi = True
            elif t in cls.PARODY_FANDOM_NAMES or t in PARODY_FANDOM_MAP or t.lower() in PARODY_FANDOM_MAP:
                add_fandom(t)
            else:
                if t not in content_traits:
                    content_traits.append(t)

        # 3. 원작이 아직 미확정이고 컨텍스트가 주어졌으면 컨텍스트에서 원작/다중 탐지
        if context_text and not is_multi and len(fandoms) < 2:
            sanitized_ctx = re.sub(
                r'https?://\S+|\b[\w-]+\.(?:com|net|org|kr|co\.kr|wiki|live|jp|cn)\b',
                ' ', context_text, flags=re.IGNORECASE
            )
            for trait_name, patterns in TRAIT_PATTERNS:
                if trait_name in ("종합", "다중"):
                    if any(re.search(p, sanitized_ctx, re.IGNORECASE) for p in patterns):
                        is_multi = True
                elif trait_name in cls.PARODY_FANDOM_NAMES:
                    if any(re.search(p, sanitized_ctx, re.IGNORECASE) for p in patterns):
                        add_fandom(trait_name)
            # PARODY_FANDOM_MAP 중 명확한 고유 원작 키워드 추가 탐지 (원펀맨, 우마무스메, 탄서성공, 보가몽, 권유, 궤비, 우치하, 사륜안, 귀멸, 커쉐 등)
            if not is_multi and len(fandoms) < 2:
                title_fandom_hints = [
                    ("원펀맨", "원펀맨"), ("우마무스메", "우마무스메"), ("탄서성공", "탄서성공"),
                    ("보가몽", "포켓몬스터"), ("권유：", "왕좌의 게임"), ("권유:", "왕좌의 게임"),
                    ("궤비：", "신비의 제왕"), ("궤비:", "신비의 제왕"), ("신비의 제왕", "신비의 제왕"),
                    ("우치하", "나루토"), ("사륜안", "나루토"), ("코노하", "나루토"), ("목엽", "나루토"),
                    ("귀멸：", "귀멸의 칼날"), ("귀멸:", "귀멸의 칼날"), ("귀멸의 칼날", "귀멸의 칼날"),
                    ("커쉐", "명탐정 코난"), ("페어리 테일", "페어리테일"), ("페어리테일", "페어리테일"),
                    ("반지의 제왕", "반지의 제왕"), ("다이아몬드 A", "다이아몬드 A"),
                    ("갓 밸리", "원피스"), ("그랜드 라인", "원피스"), ("록스해적단", "원피스"),
                    ("왕좌의 게임", "왕좌의 게임"), ("아에곤", "왕좌의 게임"),
                    ("실지주", "실력지상주의"), ("만위", "마블"),
                    ("발짝만큼의 거리", "해리포터"), ("닌계", "나루토"),
                    ("헌터x헌터", "헌터x헌터"), ("헌터X헌터", "헌터x헌터"), ("헌터헌터", "헌터x헌터"),
                    ("레지던트이블", "레지던트이블"), ("레지던트 이블", "레지던트이블"), ("바이오하자드", "레지던트이블"),
                    ("짱구는 못말려", "짱구는 못말려"), ("납필소신", "짱구는 못말려"),
                    ("투파창궁", "투파창궁"), ("두파창궁", "투파창궁"),
                    ("봇치 더 록", "봇치 더 록"), ("봇치더록", "봇치 더 록"),
                ]
                for hint_kw, norm_f in title_fandom_hints:
                    if hint_kw in sanitized_ctx:
                        add_fandom(norm_f)

        if is_multi or len(fandoms) >= 2:
            resolved_primary = "다중 패러디"
        elif len(fandoms) == 1:
            resolved_primary = f"{fandoms[0]} 패러디"
        else:
            resolved_primary = "패러디"

        return resolved_primary, content_traits[:2]

    @classmethod
    def parse_existing_tag(cls, tag_str: str) -> Tuple[str, List[str]]:
        """
        태그 문자열 (예: "SF, 시스템" 또는 "언정, 궁투, 빙의" 또는 "나루토 패러디, 시스템, 빙의")을 파싱하여
        메인 장르와 특징 키워드 목록으로 분리
        - '신무협'은 항상 '무협'으로 통일
        - '시스템'은 주 장르가 아니므로 부가 키워드로만 취급
        - 패러디는 '<원작> 패러디' 또는 '다중 패러디'로 통합하고 내용 특징 최대 2개 보존
        """
        if not tag_str:
            return "", []
            
        clean_tag = tag_str.strip(" []()")
        
        if "," in clean_tag:
            tokens = [t.strip() for t in clean_tag.split(",") if t.strip()]
        elif cls._is_parody_genre(clean_tag):
            tokens = [clean_tag]
        else:
            tokens = [t.strip() for t in clean_tag.split() if t.strip()]
            
        if not tokens:
            return "", []
            
        # 신무협 -> 무협 정규화, 사이트명 'DC'(DCINSIDE) 제거
        tokens = [
            "무협" if t in ("신무협", "퓨전무협", "전통무협", "전통 무협") else t
            for t in tokens
            if t.strip().upper() not in ("DC", "DCINSIDE")
        ]
        
        primary_genre = ""
        additional_keywords = []
        
        # 주 장르와 부가 키워드 분리 ('시스템'은 주 장르 불가)
        for t in tokens:
            if t == "시스템":
                if "시스템" not in additional_keywords:
                    additional_keywords.append("시스템")
            elif not primary_genre and (t in GENRE_ALIAS_MAP or cls._is_parody_genre(t) or t in [
                '판타지', '현대', '현판', '무협', '선협', '스포츠', '퓨판', '역사', '로판', '로맨스', '겜판', '언정', '공포', '패러디', 'SF'
            ]):
                primary_genre = GENRE_ALIAS_MAP.get(t, t)
                if primary_genre in ("신무협", "퓨전무협", "전통무협", "전통 무협"):
                    primary_genre = "무협"
            else:
                if t and t not in additional_keywords and t != primary_genre:
                    additional_keywords.append(t)
                    
        # tokens 중 주 장르가 식별되지 않은 경우 (예: [시스템], [시스템, 회귀] 등)
        if not primary_genre and tokens:
            for t in tokens:
                if t != "시스템" and t != "소설":
                    primary_genre = t
                    break

        if cls._is_parody_genre(primary_genre):
            return cls._resolve_parody_primary_and_traits(primary_genre, additional_keywords)

        # 로판/언정/로맨스 주 장르에는 '로맨스' 부가 특징을 중복 표기하지 않음
        if primary_genre in ("로판", "언정", "로맨스"):
            additional_keywords = [k for k in additional_keywords if k != "로맨스"]

        return primary_genre, additional_keywords[:2]

    @classmethod
    def extract_traits(
        cls,
        primary_genre: str,
        title: str = "",
        web_snippet: str = "",
        web_tags: Optional[List[str]] = None,
        existing_keywords: Optional[List[str]] = None
    ) -> List[str]:
        """
        메인 장르와 콘텍스트(제목, 웹 스니펫, 웹 태그 등)로부터 특징 키워드 추출 (최대 2개)
        """
        # 1. 기존 원본 태그 키워드가 지정되어 있으면 그대로 보존 (최우선)
        if existing_keywords:
            filtered_existing = [
                k for k in existing_keywords
                if not (primary_genre in ("로판", "언정", "로맨스") and k == "로맨스")
            ]
            return filtered_existing[:2]

        selected_traits: List[str] = []
        selected_set: Set[str] = set()
        selected_set.add(primary_genre)

        # URL/도메인 노이즈 제거 (예: dcinside.com -> DC 오탐 방지)
        sanitized_snippet = re.sub(r'https?://\S+|\b[\w-]+\.(?:com|net|org|kr|co\.kr|wiki|live|jp|cn)\b', ' ', web_snippet or '', flags=re.IGNORECASE)
        title_and_tags_text = " ".join([title] + (web_tags or []))
        combined_text = " ".join([title_and_tags_text, sanitized_snippet])
        if not combined_text.strip():
            return selected_traits

        # 패러디 전용 원작/팬덤 특성은 주 장르가 '패러디'가 아니면 웹 스니펫에서 자동 오염되지 않도록 제목/태그로 한정
        PARODY_FANDOM_TRAITS = {
            "드래곤볼", "원피스", "나루토", "투라대륙", "블리치", "해리포터",
            "포켓몬스터", "포켓몬", "명탐정 코난", "주술회전", "귀멸의 칼날",
            "마블", "DC", "완미세계", "붕괴 스타레일", "신비의 제왕", "미드",
            "워해머", "원신", "던만추", "엘든링", "뱅드림", "블랙클로버",
            "서유기", "실력지상주의", "어과초", "오버로드", "이누야샤",
            "이토준지", "캄피오네", "타입문", "페어리테일", "몬스터 헌터", "모던패밀리",
            "레지던트이블", "짱구는 못말려", "사키", "투파창궁", "헌터x헌터", "왕좌의 게임", "봇치 더 록"
        }
        # 웹 스니펫의 타 작품 추천/리뷰 노이즈로 오부착되기 쉬운 특성은 제목+공식 웹태그에서만 추출
        TITLE_AND_TAG_ONLY_TRAITS = {
            "농촌", "종말", "말세", "괴담", "군사", "첩보", "재테크", "가족",
            "헌터", "코미디", "힐링", "일상", "생존", "학원", "요리", "방송", "던전"
        }

        for trait_name, patterns in TRAIT_PATTERNS:
            if trait_name in selected_set or trait_name in primary_genre:
                continue
                
            if trait_name == "빙의" and "책빙의" in selected_set:
                continue
            if trait_name == "말세" and "종말" in selected_set:
                continue
            if trait_name == "종말" and "말세" in selected_set:
                continue
            if trait_name == "궁정" and "궁투" in selected_set:
                continue
            if trait_name in ["종합", "다중"]:
                continue
            # 로판/언정/로맨스 주 장르에는 '로맨스' 부가 특징을 중복 표기하지 않음
            if trait_name == "로맨스" and primary_genre in ("로판", "언정", "로맨스"):
                continue

            # 패러디 원작 팬덤은 주 장르('<원작> 패러디' / '다중 패러디')로 통합하므로 내용 특징 슬롯에서 제외
            if trait_name in PARODY_FANDOM_TRAITS:
                if cls._is_parody_genre(primary_genre):
                    continue
                if trait_name in ("DC", "원피스", "드래곤볼", "미드", "몬스터 헌터"):
                    continue
                target_text = title_and_tags_text
            elif trait_name in TITLE_AND_TAG_ONLY_TRAITS:
                target_text = title_and_tags_text
            elif trait_name in ("삼국지", "궁정", "궁투") and primary_genre in ("현판", "스포츠", "겜판"):
                # 웹 스니펫의 타 작품 추천으로 '삼국지'/'궁정'이 현대·스포츠물에 오염되는 것 방지
                target_text = title_and_tags_text
            else:
                target_text = combined_text
                
            # 연예계/아이돌/방송 소재에서 '재벌'만 매칭된 경우 재테크 특성 제외 (단순 배경 설정)
            if trait_name == "재테크":
                is_entertainment = bool(re.search(r"아이돌|얼굴천재|연예[계인]|배우|가수|스타|매니저|방송인", combined_text, re.IGNORECASE))
                has_actual_finance = bool(re.search(r"재테크|주식|투자|건물주|창업|돈벌기|부동산|자산가|가가1990|1990|致富|炒股", combined_text, re.IGNORECASE))
                if is_entertainment and not has_actual_finance:
                    continue
                
            for pattern in patterns:
                flags = 0 if trait_name == "DC" else re.IGNORECASE
                if re.search(pattern, target_text, flags):
                    selected_traits.append(trait_name)
                    selected_set.add(trait_name)
                    if trait_name == "책빙의" and "빙의" in selected_traits:
                        selected_traits.remove("빙의")
                        selected_set.remove("빙의")
                    break
                    
            if len(selected_traits) >= 2:
                break

        # [시스템 키워드 필수 보장] 내용의 핵심 서사 장치가 시스템일 경우 반드시 '시스템' 태그 포함
        if "시스템" not in selected_traits and "시스템" != primary_genre:
            system_check_patterns = [
                r"시스템", r"계통", r"系統", r"系统", r"치트", r"출석\s*체크", r"상태창",
                r"모의기", r"模拟器", r"시뮬레이터", r"인생시뮬", r"골드핑거", r"金手指",
                r"사인", r"签到", r"역습계통", r"수많은\s*세계.*시작", r"쉐임리스부터\s*시작한다", r"诸天从.*开始"
            ]
            if any(re.search(pat, combined_text, re.IGNORECASE) for pat in system_check_patterns):
                if len(selected_traits) >= 2:
                    # '사합원'이 있으면 사합원은 소재로서 보존하고, 두 번째 자리를 '시스템'으로 교체
                    if "사합원" in selected_traits:
                        selected_traits = ["사합원", "시스템"]
                    elif "미드" in selected_traits:
                        selected_traits = ["미드", "시스템"]
                    else:
                        selected_traits = [selected_traits[0], "시스템"]
                else:
                    selected_traits.append("시스템")

        if "미드" in selected_traits and "시스템" in selected_traits:
            selected_traits = ["미드", "시스템"]

        return selected_traits[:2]

    @classmethod
    def format_genre_tag(
        cls,
        primary_genre: str,
        title: str = "",
        web_snippet: str = "",
        web_tags: Optional[List[str]] = None,
        existing_keywords: Optional[List[str]] = None,
        country: Optional[str] = None
    ) -> str:
        """
        메인 장르와 추출된 특징 키워드를 포맷팅된 장르 문자열로 반환
        """
        if not primary_genre or primary_genre == "미분류":
            return primary_genre or "미분류"

        # [신무협/퓨전무협은 항상 '무협'으로 통일]
        if primary_genre in ("신무협", "퓨전무협", "전통무협", "전통 무협") or "신무협" in primary_genre:
            primary_genre = "무협"

        all_text_ctx = f"{title} {web_snippet} {' '.join(web_tags or [])}"

        # ['시스템'은 주 장르가 아니며 장르 부가 키워드일 뿐임]
        # primary_genre가 '시스템'인 경우 문맥에 맞는 실제 주 장르로 교정하고 '시스템'을 키워드로 보장
        if primary_genre == "시스템":
            if not existing_keywords:
                existing_keywords = ["시스템"]
            elif "시스템" not in existing_keywords:
                existing_keywords = ["시스템"] + list(existing_keywords)

            if any(re.search(pat, all_text_ctx, re.IGNORECASE) for pat in [r"수선", r"선협", r"종문", r"도주", r"비승"]):
                primary_genre = "선협"
            elif any(re.search(pat, all_text_ctx, re.IGNORECASE) for pat in [r"무림", r"강호", r"문파", r"검협"]):
                primary_genre = "무협"
            elif any(re.search(pat, all_text_ctx, re.IGNORECASE) for pat in [r"마법", r"엘프", r"드래곤", r"제국", r"마왕"]):
                primary_genre = "판타지"
            else:
                primary_genre = "현판"

        # 사합원 소설의 장르 보정: 사합원물은 치뎬(남성향) 연대/도시물이 주류이므로 여성향 클리셰가 없으면 기본 '현판'
        is_sahapwon = any(re.search(pat, all_text_ctx, re.IGNORECASE) for pat in [r"사합원", r"4합원", r"四合院"])
        if is_sahapwon:
            female_cliche_patterns = [
                r"여주", r"교처", r"낭자", r"단총", r"복보", r"천금", r"궁투", r"택투",
                r"시어머니", r"시집", r"포태", r"소내포", r"아내", r"부군", r"공간물자", r"수신공간"
            ]
            has_female_cliche = any(re.search(fk, all_text_ctx, re.IGNORECASE) for fk in female_cliche_patterns)
            if not has_female_cliche:
                if primary_genre in ['언정', '로판', '로맨스', '역사', '미분류']:
                    primary_genre = "현판"

        # 로판/로맨스의 경우 중국 웹소설 판단 시 '언정'으로 전환 (사합원 및 일본 소설 제외)
        elif primary_genre in ['로판', '로맨스', '로맨스판타지'] or '로판' in primary_genre or '로맨스' in primary_genre:
            if country == 'CN':
                primary_genre = "언정"
            elif country not in ('KR', 'JP'):
                has_japanese = bool(re.search(r'[぀-ゟ゠-ヿ]', f"{title} {all_text_ctx}"))
                if not has_japanese:
                    from core.utils.genre_mapping import GenreMappingLoader
                    from core.utils.novel_origin_detector import NovelOriginDetector
                    origin_res = NovelOriginDetector.detect(title=title, raw_name=title)
                    if origin_res.country == 'CN' or GenreMappingLoader.is_chinese_romance(title, title):
                        primary_genre = "언정"

        # 패러디 주 장르 통합 ('<원작> 패러디' / '다중 패러디' / '패러디') + 내용 특징 최대 2개 확보
        # 주의: web_snippet은 타 작품 언급으로 다중 패러디 오판을 유발하므로 제목+웹태그만 컨텍스트로 사용
        if cls._is_parody_genre(primary_genre):
            parody_title_ctx = f"{title} {' '.join(web_tags or [])}".strip()
            primary_genre, resolved_existing = cls._resolve_parody_primary_and_traits(
                primary_genre=primary_genre,
                keywords=existing_keywords,
                context_text=parody_title_ctx
            )
            existing_keywords = resolved_existing if resolved_existing else None

        traits = cls.extract_traits(
            primary_genre=primary_genre,
            title=title,
            web_snippet=web_snippet,
            web_tags=web_tags,
            existing_keywords=existing_keywords
        )
        
        all_items = [primary_genre] + traits
        return ", ".join(all_items)
