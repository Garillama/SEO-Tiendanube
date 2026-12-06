"""Secret-free bounded PDF child. Only three bundled data resources may be loaded."""
import json
import resource
import sys
import time

MAX_INPUT = 2 * 1024 * 1024
MAX_OUTPUT = 8 * 1024 * 1024


def main():
    resource.setrlimit(resource.RLIMIT_AS,(1024*1024*1024,1024*1024*1024))
    resource.setrlimit(resource.RLIMIT_CPU,(40,40))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_FSIZE,(MAX_OUTPUT,MAX_OUTPUT))
    raw=sys.stdin.buffer.read(MAX_INPUT+1)
    if len(raw)>MAX_INPUT:
        raise ValueError('Input budget')
    payload=json.loads(raw)
    from weasyprint import HTML, __version__
    from weasyprint.text.fonts import FontConfiguration
    from weasyprint.urls import URLFetcher, FatalURLFetchingError
    allowed=set(payload['assets'])
    class BundledFetcher(URLFetcher):
        def fetch(self,url,headers=None):
            if url not in allowed or not url.startswith('data:'):
                raise FatalURLFetchingError('Resource not bundled')
            return super().fetch(url,headers)
    fetcher=BundledFetcher(allowed_protocols={'data'},allow_redirects=False,fail_on_errors=True)
    started=time.monotonic()
    document=HTML(string=payload['html'],url_fetcher=fetcher).render(font_config=FontConfiguration())
    if not 1 <= len(document.pages) <= 100:
        raise ValueError('Page budget')
    pdf=document.write_pdf(pdf_tags=True)
    if not pdf.startswith(b'%PDF-') or len(pdf)>MAX_OUTPUT:
        raise ValueError('Output budget')
    meta={'name':'WeasyPrint','version':__version__,'pages':len(document.pages),'seconds':round(time.monotonic()-started,3),
        'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    sys.stdout.buffer.write(json.dumps(meta).encode()+b'\n'+pdf)


if __name__=='__main__':
    try:
        main()
    except Exception:
        sys.exit(1)
