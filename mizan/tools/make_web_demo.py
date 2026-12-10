#!/usr/bin/env python3
# يبني نسخة تجربة «ميزان» تنفتح بالهاتف بلا حاسبة: index.html نفسها + web_demo_mock.js (ميزان وكاميرا وهميات بالمتصفح).
# python3 tools/make_web_demo.py <ملف الإخراج>
import os, re, sys
D = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(D)
h = open(os.path.join(R, 'index.html'), encoding='utf-8').read(); mock = open(os.path.join(D, 'web_demo_mock.js'), encoding='utf-8').read()
style = re.search(r'<style>.*?</style>', h, re.S).group(0)
body = re.search(r'<body>(.*)</body>', h, re.S).group(1)
body = body.replace('<script>', '<script>\n' + mock + '\n', 1)
body = body.replace('<p class="mut">اكتب رمز الدخول (6 أرقام).<br>تلگاه بشاشة البرنامج على حاسبة المحل.</p>',
                    '<p class="mut">🧪 <b>نسخة تجربة</b>: ميزان وكاميرا وهميات، حتى تشوف شلون يشتغل قبل ما توصل القطع.<br>رمز الدخول: <b dir="ltr">123456</b></p>')
style = style.replace('<style>', '<style>\n/* VOICE work tool (the real phone app, unchanged)\n   IDEA the shop PC app itself, running on the phone with a pretend scale\n   PICTURE the live scale card and the alert with its photos\n   COLOUR fixed night palette of the app: navy ground, blue, green, red\n   TYPE system sans\n   LAYOUT one column, bottom tab bar on phone and laptop */\nbody{overflow-x:clip;direction:rtl}', 1)
out = ('<title>ميزان تجربة</title>\n<meta name="claude:search" content="نسخة تجربة من صفحة هاتف ميزان: ميزان علّاگة وكاميرا وهميات. تدوس شيل علبة وتشوف الوزن ينقص والحدث يطلع بالتنبيهات ويّا صور الكاميرا، وتنتظر البيع دقيقة. صفحة تطبيق داكنة بأربع تبويبات بالأسفل.">\n'
       '<meta name="theme-color" content="#0b1a36">\n<script>document.documentElement.dir="rtl";document.documentElement.lang="ar"</script>\n' + style + '\n' + body)
open(sys.argv[1], 'w', encoding='utf-8').write(out); print(sys.argv[1], len(out))
