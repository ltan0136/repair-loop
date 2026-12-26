"""Source harnesses and three separately authored probes per historical defect."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Spec:
    issue: str
    prelude: str
    public: str
    accept: str
    audit: str


CASES = {
    "black-17": Spec(
        "Decode empty Python sources as empty text with LF. Preserve encoding detection and universal newlines.",
        "from __future__ import annotations\nimport io, tokenize",
        r"self.assertEqual(decode_bytes(b''), ('', 'utf-8', '\n'))",
        r"""self.assertEqual(decode_bytes(b'\xef\xbb\xbf'), ('', 'utf-8-sig', '\n'))
self.assertEqual(decode_bytes(b'print(1)\r\n'), ('print(1)\n', 'utf-8', '\r\n'))""",
        r"""self.assertEqual(decode_bytes(bytes())[0], '')
self.assertEqual(decode_bytes(b'# coding: latin-1\n\xe9')[0], '# coding: latin-1\né')""",
    ),
    "cookiecutter-03": Spec(
        "The numbered menu already lists its choices. Prevent click.prompt showing them a second time. Preserve validation and default selection.",
        """from collections import OrderedDict
from types import SimpleNamespace
def ask(prompt, type, default, show_choices=True):
    if show_choices:
        raise AssertionError('duplicate choice list')
    return default
click = SimpleNamespace(Choice=tuple, prompt=ask)""",
        "self.assertEqual(read_user_choice('size', ['s', 'm']), 's')",
        """self.assertEqual(read_user_choice('colour', ['red']), 'red')
with self.assertRaises(ValueError):
    read_user_choice('empty', [])""",
        """self.assertEqual(read_user_choice('quantity', [7, 3, 2]), 7)
with self.assertRaises(TypeError):
    read_user_choice('wrong', ('yes', 'no'))""",
    ),
    "luigi-24": Spec(
        "Pass each dictionary property as one name=value argv element. Embedded shell quotes corrupt the argument when launched without a shell.",
        "",
        "self.assertEqual(_dict_arg(None, '--conf', {'x':'a'}), ['--conf', 'x=a'])",
        """self.assertEqual(_dict_arg(None, '-D', {'a':1,'b':'two words'}), ['-D','a=1','-D','b=two words'])
self.assertEqual(_dict_arg(None, '-D', {}), [])""",
        """self.assertEqual(_dict_arg(None, 'p', {'x':'a=b'}), ['p','x=a=b'])
self.assertEqual(_dict_arg(None, 'p', None), [])""",
    ),
    "scrapy-02": Spec(
        "A local cache with no size limit should never evict. Positive limits must still remove the oldest item first.",
        "from collections import OrderedDict\nclass LocalCache(OrderedDict):\n    limit = None",
        "cache = LocalCache()\ncache['x'] = 7\nself.assertEqual(cache['x'], 7)",
        """cache = LocalCache()
cache.limit = 0
for i in range(3):
    cache[i] = i
self.assertEqual(list(cache), [0, 1, 2])""",
        """cache = LocalCache()
cache['x'] = 2
cache.limit = 1
cache['y'] = 42
self.assertEqual(list(cache.items()), [('y', 42)])""",
    ),
    "scrapy-17": Spec(
        "For unknown HTTP codes use the phrase 'Unknown Status'. Known status names must still be returned with their code.",
        """from types import SimpleNamespace
from http.client import responses
http = SimpleNamespace(RESPONSES=responses)
def to_native_str(value):
    if not isinstance(value, str):
        raise TypeError('expected a string')
    return value""",
        "self.assertEqual(response_status_message(799), '799 Unknown Status')",
        """self.assertEqual(response_status_message(999), '999 Unknown Status')
self.assertEqual(response_status_message(404), '404 Not Found')""",
        """self.assertEqual(response_status_message('600'), '600 Unknown Status')
self.assertEqual(response_status_message(200), '200 OK')""",
    ),
    "scrapy-18": Spec(
        "Read a Content-Disposition filename from Latin-1 header bytes, including characters invalid in UTF-8. Preserve the fallback for missing filenames.",
        """from types import SimpleNamespace
Response = object()
def to_native_str(value, encoding='utf-8', errors='strict'):
    return value.decode(encoding, errors) if isinstance(value, bytes) else value
resolver = SimpleNamespace(from_filename=lambda name: name)""",
        r"""self.assertEqual(from_content_disposition(resolver,b'attachment;filename="caf\xe9.txt"'), 'café.txt')""",
        r"""self.assertEqual(from_content_disposition(resolver,b'inline;filename="\xe4.png"'), 'ä.png')
self.assertIs(from_content_disposition(resolver,b'inline'), Response)""",
        r"""self.assertEqual(from_content_disposition(resolver,b'attachment;filename=\xf1.zip'), 'ñ.zip')
self.assertEqual(from_content_disposition(resolver,'inline;filename=a'), 'a')""",
    ),
    "scrapy-29": Spec(
        "Render hostless request URLs as bytes with an empty Host value. Preserve the path, query, request body and normal hosts.",
        """from urllib.parse import urlparse, urlunparse
from types import SimpleNamespace
def urlparse_cached(request):
    return urlparse(request.url)
def to_bytes(value):
    return value if isinstance(value,bytes) else value.encode('utf-8')
def sample(url):
    return SimpleNamespace(method='GET',url=url,headers=None,body=b'data')""",
        r"self.assertIn(b'Host: \r\n', request_httprepr(sample('file:///tmp/a')))",
        r"""self.assertEqual(request_httprepr(sample('/b?q=2')), b'GET /b?q=2 HTTP/1.1\r\nHost: \r\n\r\ndata')
self.assertIn(b'Host: example.org', request_httprepr(sample('https://example.org')))""",
        r"""self.assertTrue(request_httprepr(sample('file:///file.txt')).endswith(b'Host: \r\n\r\ndata'))
self.assertIn(b'Host: example.net', request_httprepr(sample('http://example.net/x')))""",
    ),
    "thefuck-01": Spec(
        "Recognize pip's quoted unknown command and suggested replacement even with punctuation and digits. Keep unrelated arguments unchanged.",
        """import re
def replace_argument(text, old, new):
    return ' '.join(new if item==old else item for item in text.split())
from types import SimpleNamespace
def sample(bad,good):
    return SimpleNamespace(script='pip '+bad+' x', output='ERROR: unknown command "' + bad + '" - maybe you meant "' + good + '"')""",
        "self.assertEqual(get_new_command(sample('no-op','noop')), 'pip noop x')",
        """self.assertEqual(get_new_command(sample('ls2','ls-2')), 'pip ls-2 x')
self.assertEqual(get_new_command(sample('lis','list')), 'pip list x')""",
        """self.assertEqual(get_new_command(sample('ab_cd','A.B')), 'pip A.B x')
self.assertEqual(get_new_command(sample('typo','valid2')), 'pip valid2 x')""",
    ),
    "thefuck-13": Spec(
        "Recognize the existing-branch fatal diagnostic regardless of which Git subcommand produced it. Other diagnostics should not match.",
        "from types import SimpleNamespace",
        """self.assertTrue(match(SimpleNamespace(script='git checkout -b test', stderr="fatal: A branch named 'test' already exists.")))""",
        """self.assertTrue(match(SimpleNamespace(script='git switch -c beta', stderr="fatal: A branch named 'beta' already exists.")))
self.assertFalse(match(SimpleNamespace(script='git branch', stderr='not a git repository')))""",
        """self.assertTrue(match(SimpleNamespace(script='git co -b a', stderr="fatal: A branch named 'a' already exists.")))
self.assertFalse(match(SimpleNamespace(script='git branch', stderr="fatal: A branch named 'a' was removed.")))""",
    ),
    "thefuck-15": Spec(
        "The Git pathspec error can appear without a follow-up suggestion to add the file. Recognize the core diagnostic on its own.",
        "from types import SimpleNamespace",
        """self.assertTrue(match(SimpleNamespace(stderr="error: pathspec 'a' did not match any file(s) known to git.")))""",
        """self.assertTrue(match(SimpleNamespace(stderr="error: pathspec 'b.txt' did not match any file(s) known to git.")))
self.assertFalse(match(SimpleNamespace(stderr="Did you forget to 'git add'?")))""",
        r"""self.assertTrue(match(SimpleNamespace(stderr="did not match any file(s) known to git.\n")))
self.assertFalse(match(SimpleNamespace(stderr="file not found")))""",
    ),
    "tornado-09": Spec(
        "Treat None as an omitted set of query parameters and return the URL unchanged, preserving its exact spelling. Continue accepting mappings and ordered pairs.",
        "from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode",
        "self.assertEqual(url_concat('/path', None), '/path')",
        """self.assertEqual(url_concat('/a?x=a%20b#z', None), '/a?x=a%20b#z')
self.assertEqual(url_concat('/b', {'k': 'v'}), '/b?k=v')""",
        """self.assertEqual(url_concat('/q?q=1&q=2', None), '/q?q=1&q=2')
self.assertEqual(url_concat('/q?k=1', [('k',2)]), '/q?k=1&k=2')
with self.assertRaises(TypeError):
    url_concat('/q', 0)""",
    ),
    "tqdm-01": Spec(
        "For ordinary Python iterables the start argument of tenumerate should offset the yielded indices without changing the progress wrapper's total.",
        "def tqdm_auto(iterable, total=None, **kwargs):\n    return iterable",
        "self.assertEqual(list(tenumerate('ab', start=3)), [(3,'a'),(4,'b')])",
        """self.assertEqual(list(tenumerate([1], -2)), [(-2,1)])
self.assertEqual(list(tenumerate([8])), [(0,8)])""",
        """seen = []
def bar(items, *args, **kwargs):
    seen.append((args,kwargs))
    return items
self.assertEqual(list(tenumerate(iter([4,6]), 8, tqdm_class=bar, desc='d')), [(8,4),(9,6)])
self.assertEqual(seen, [((), {'desc':'d'})])""",
    ),
    "tqdm-07": Spec(
        "Only split command-line options at token boundaries. Hyphens inside a value must stay part of that value.",
        "import re",
        "self.assertEqual(RE_SHLEX.findall('tqdm --desc a-b'), ['desc'])",
        """self.assertEqual(RE_SHLEX.findall('p -x two-words --unit it'), ['x','unit'])
self.assertEqual(RE_SHLEX.findall('--help'), ['help'])""",
        """self.assertEqual(RE_SHLEX.findall('run --foo x--y -z 3'), ['foo','z'])
self.assertEqual(RE_SHLEX.findall('q --long-name a'), ['long-name'])""",
    ),
    "youtube-dl-03": Spec(
        "Unescape each valid HTML character reference even if it follows a bare ampersand. Leave stray ampersands and unknown names intact.",
        """import html.entities, re
compat_str = str
def _htmlentity_transform(text):
    name = text[:-1]
    if name in html.entities.name2codepoint:
        return chr(html.entities.name2codepoint[name])
    return '&' + text""",
        "self.assertEqual(unescapeHTML('a & b &amp; c'), 'a & b & c')",
        """self.assertEqual(unescapeHTML('x&&lt;'), 'x&<')
self.assertIsNone(unescapeHTML(None))""",
        """self.assertEqual(unescapeHTML('&&&gt;&amp;'), '&&>&')
self.assertEqual(unescapeHTML('&missing;'), '&missing;')""",
    ),
    "youtube-dl-11": Spec(
        "The relaxed number converter should pass through non-string inputs unchanged and keep accepting formatted integer strings.",
        "import re\ncompat_str=str",
        "self.assertEqual(str_to_int(34), 34)",
        """self.assertIs(str_to_int(False), False)
self.assertEqual(str_to_int('1,002'), 1002)""",
        """self.assertEqual(str_to_int(4.5), 4.5)
self.assertIsNone(str_to_int(None))
self.assertEqual(str_to_int('+32.000'), 32000)""",
    ),
    "youtube-dl-13": Spec(
        "A full authority URL with a valid scheme must work even when the base is missing. Continue to join relative paths against a valid web base.",
        "from urllib import parse as compat_urlparse\nimport re\ncompat_str = str",
        "self.assertEqual(urljoin(None,'ftp://abc.example/a'), 'ftp://abc.example/a')",
        """self.assertEqual(urljoin('', 'custom+v2://abc.example'), 'custom+v2://abc.example')
self.assertEqual(urljoin('https://abc.example/sub/', 'x'), 'https://abc.example/sub/x')""",
        """self.assertEqual(urljoin(None, b'rtmp://host/live'), 'rtmp://host/live')
self.assertIsNone(urljoin(None, '3bad://host/'))
self.assertIsNone(urljoin(None, 'relative'))""",
    ),
    "youtube-dl-17": Spec(
        "Omit unset boolean options completely. Continue to emit explicitly false values, including in the single-argument separator form.",
        "",
        "self.assertEqual(cli_bool_option({}, '--size', 'size'), [])",
        """self.assertEqual(cli_bool_option({'a':None}, '-a', 'a'), [])
self.assertEqual(cli_bool_option({'a':False}, '-a', 'a'), ['-a','false'])""",
        """self.assertEqual(cli_bool_option({}, '-v', 'verbose', separator='='), [])
self.assertEqual(cli_bool_option({'v':True}, '-v', 'v', separator='='), ['-v=true'])""",
    ),
    "youtube-dl-27": Spec(
        "In a subtitle clock timestamp the separator before the fractional seconds can also be a colon. Preserve decimal seconds and time offsets.",
        "import re",
        "self.assertAlmostEqual(parse_dfxp_time_expr('00:00:01:50'), 1.5)",
        """self.assertAlmostEqual(parse_dfxp_time_expr('01:02:03:125'), 3723.125)
self.assertEqual(parse_dfxp_time_expr('33s'), 33.0)""",
        """self.assertAlmostEqual(parse_dfxp_time_expr('00:01:12:7'), 72.7)
self.assertAlmostEqual(parse_dfxp_time_expr('00:01:12.25'), 72.25)
self.assertIsNone(parse_dfxp_time_expr('invalid'))""",
    ),
    "youtube-dl-28": Spec(
        "When a numeric HTML entity is outside the Unicode range, keep the literal entity with its delimiters. Valid numeric and named entities still decode.",
        "import re, html.entities as compat_html_entities\ncompat_chr = chr",
        "self.assertEqual(_htmlentity_transform('#99999999'), '&#99999999;')",
        """self.assertEqual(_htmlentity_transform('#x110000'), '&#x110000;')
self.assertEqual(_htmlentity_transform('#x61'), 'a')""",
        """self.assertEqual(_htmlentity_transform('#1114112'), '&#1114112;')
self.assertEqual(_htmlentity_transform('gt'), '>')
self.assertEqual(_htmlentity_transform('#64'), '@')""",
    ),
    "youtube-dl-43": Spec(
        "Extract the last path segment from deep web URLs. Ignore query strings, fragments and an optional trailing slash. Return an empty string for a URL with no path.",
        "import re",
        "self.assertEqual(url_basename('https://host/a/b/file.ogg'), 'file.ogg')",
        """self.assertEqual(url_basename('//host/one/two/three/four/?x=1'), 'four')
self.assertEqual(url_basename('https://host/'), '')""",
        """self.assertEqual(url_basename('http://a.example/x/y/z#foo/bar'), 'z')
self.assertEqual(url_basename('https://host/b?u=/broken'), 'b')""",
    ),
}
