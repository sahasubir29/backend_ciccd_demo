import requests

from requests.adapters import HTTPAdapter

from urllib3.util.retry import Retry


# ==========================================
# SESSION
# ==========================================

session = requests.Session()


# ==========================================
# RETRY STRATEGY
# ==========================================

retry_strategy = Retry(

    total=3,

    backoff_factor=1,

    status_forcelist=[
        429,
        500,
        502,
        503,
        504
    ],

    allowed_methods=[
        "HEAD",
        "GET",
        "OPTIONS"
    ]
)


# ==========================================
# HTTP ADAPTER
# ==========================================

adapter = HTTPAdapter(
    max_retries=retry_strategy
)

session.mount(
    "http://",
    adapter
)

session.mount(
    "https://",
    adapter
)


# ==========================================
# DEFAULT HEADERS
# ==========================================

DEFAULT_HEADERS = {

    "User-Agent": (

        "Mozilla/5.0 "

        "(Windows NT 10.0; Win64; x64) "

        "AppleWebKit/537.36 "

        "(KHTML, like Gecko) "

        "Chrome/122.0 Safari/537.36"
    )
}


# ==========================================
# FETCH URL
# ==========================================

def fetch_url(
    url,
    method="GET",
    timeout=20
):

    response = session.request(

        method=method,

        url=url,

        timeout=timeout,

        allow_redirects=True,

        headers=DEFAULT_HEADERS
    )

    return response