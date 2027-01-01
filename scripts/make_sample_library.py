# -*- coding: utf-8 -*-
"""生成星流书阁公版合成示例书库（纯原创短文本，无第三方版权，离线、确定）。

用法：
    python scripts/make_sample_library.py [输出目录]
默认输出到 docs/示例书库/；包含 TXT 与简易 EPUB，供截图、演示、回归和首次体验使用。
"""
import os
import sys
import uuid
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "示例书库")

BOOKS = [
    ("星流书阁示例 - 月夜书店.txt", "月夜书店", "星流书阁示例组", [
        ("第一章 雨夜开门", "雨下到子夜，街角那家旧书店才亮起一盏淡紫色的灯。店主人把最后一册书放回木架，听见门铃轻响。\n\n来客收起伞，抖落水珠，问有没有一本只在夜里出现的书。店主人笑了笑，指向最里面那排书架。"),
        ("第二章 借阅卡", "借阅卡上写着一个很久以前的名字。店主人没有多问，只把日期圈了出来，说：这本书会记得你读到哪一页。\n\n灯影落在纸页上，像一小片安静的月光。"),
    ]),
    ("星流书阁示例 - 云端邮差.txt", "云端邮差", "星流书阁示例组", [
        ("第一章 第一封信", "邮差只在清晨出门，自行车后座绑着蓝布包。包里没有信纸，只有一枚枚写着书名的木牌。\n\n他把木牌交给等待的人，说：今天要读的故事，已经在路上了。"),
        ("第二章 回信", "傍晚，窗台上多了一张便签：故事收到了，很好看。邮差把它夹进随身的小本子，明天继续出发。"),
    ]),
    ("星流书阁示例 - 灯塔与纸船.txt", "灯塔与纸船", "海风写作组", [
        ("第一章 纸船", "海边的孩子折了一只纸船，放进浪里。纸船绕过礁石，朝灯塔的方向漂去。\n\n灯塔看守人看见了，把灯芯拨亮了一些，让海面多一条回家的路。"),
        ("第二章 灯塔", "夜深了，纸船靠岸。看守人在船里放了一颗糖，又把船推回海里。"),
    ]),
    ("星流书阁示例 - 纸上星图.txt", "纸上星图", "海风写作组", [
        ("第一章 星图", "她在旧书里发现一页手绘星图，边角画着一只小猫。星图没有标注方位，只在空白处写着：向北，再向北。\n\n她把这页纸夹进笔记本，决定周末去看看真正的夜空。"),
        ("第二章 观测夜", "山风很轻，星星很亮。她照着纸上的线条连出十二个星座，最后一颗星落在书页折痕里。"),
    ]),
    ("星流书阁示例 - 长夜校对室.txt", "长夜校对室", "星流书阁示例组", [
        ("第一章 校对", "长夜出版社的校对室只剩一盏台灯。编辑把稿纸翻到最后一页，圈出两处多余的空行，写下：故事值得被认真对待。\n\n窗外天色渐亮，新的书稿在桌上静静躺着。"),
        ("第二章 付印", "清晨第一班车经过，印刷厂的灯也亮了。第一册样书被放进纸盒，寄往远方的读者。"),
    ]),
    ("星流书阁示例 - 旧钥匙与书架.txt", "旧钥匙与书架", "海风写作组", [
        ("第一章 钥匙", "阁楼里有一把旧钥匙，柄上刻着小书架。她试遍了家里的锁，最后打开了爷爷留下的书柜。\n\n柜门打开，里面整整齐齐摆着许多本旧书，每一本都夹着一张借条。"),
        ("第二章 书架", "借条上的字迹各不相同，日期却都停在同一年的夏天。她把书柜擦干净，决定继续把这些故事借给下一个人。"),
    ]),
    ("星流书阁示例 - 夜航笔记本.txt", "夜航笔记本", "星流书阁示例组", [
        ("第一章 起飞前", "机场候机厅的灯光明亮，她翻开一本空白笔记本，在第一页写下：今天开始记录。\n\n广播通知登机，她把笔夹在书页里，背起包走向登机口。"),
        ("第二章 云层之上", "飞机穿过云层，夜色像一张深蓝色的纸。她写下窗外的灯光，也写下想要读的那几本书的名字。"),
    ]),
    ("星流书阁示例 - 阁楼图书馆.txt", "阁楼图书馆", "海风写作组", [
        ("第一章 发现", "搬家那天，纸箱堆满了客厅。孩子在阁楼角落发现一只木箱，箱盖上写着：图书馆，请轻拿轻放。\n\n木箱里是几本手工装订的小书，扉页上都有同一个签名。"),
        ("第二章 开馆", "他们在阁楼铺了一块旧地毯，把书按颜色排好。第一位读者是楼下的猫，它趴在最厚的那本上睡着了。"),
    ]),
]


def build_epub(path, title, author, chapters):
    book_id = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/StellahynZ/shuge-library/sample/" + title))
    with zipfile.ZipFile(path, "w") as z:
        zi = zipfile.ZipInfo("mimetype"); zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, "application/epub+zip")
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>']
        spine = []
        for i, (ct, body) in enumerate(chapters):
            fn = "ch%d.xhtml" % (i + 1)
            manifest.append('<item id="ch%d" href="%s" media-type="application/xhtml+xml"/>' % (i + 1, fn))
            spine.append('<itemref idref="ch%d"/>' % (i + 1))
            paras = "".join("<p>%s</p>" % p.strip() for p in body.split("\n\n") if p.strip())
            z.writestr("OEBPS/" + fn,
                       '<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>%s</title></head>'
                       '<body><h1>%s</h1>%s</body></html>' % (ct, ct, paras))
        z.writestr("OEBPS/nav.xhtml",
                   '<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
                   '<head><title>目录</title></head><body><nav epub:type="toc"><ol>%s</ol></nav></body></html>'
                   % "".join('<li><a href="ch%d.xhtml">%s</a></li>' % (i + 1, c[0]) for i, c in enumerate(chapters)))
        opf = ('<?xml version="1.0" encoding="UTF-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bid">'
               '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="bid">%s</dc:identifier>'
               '<dc:title>%s</dc:title><dc:creator>%s</dc:creator><dc:language>zh-CN</dc:language>'
               '<meta property="dcterms:modified">2027-01-01T00:00:00Z</meta></metadata>'
               '<manifest>%s</manifest><spine>%s</spine></package>' % (book_id, title, author, "".join(manifest), "".join(spine)))
        z.writestr("OEBPS/content.opf", opf)


def main():
    os.makedirs(OUT, exist_ok=True)
    for fn, title, author, chapters in BOOKS:
        out_name = "%s - %s.txt" % (title, author)
        if fn.endswith(".txt"):
            text = "\n\n".join("%s\n\n%s" % (ct, body) for ct, body in chapters) + "\n"
            with open(os.path.join(OUT, out_name), "w", encoding="utf-8") as f:
                f.write(text)
    for fn, title, author, chapters in BOOKS[:3]:
        build_epub(os.path.join(OUT, "%s - %s.epub" % (title, author)), title, author, chapters)
    readme = os.path.join(OUT, "README.md")
    with open(readme, "w", encoding="utf-8") as f:
        f.write("# 星流书阁 · 公版合成示例书库\n\n本目录文本由星流书阁项目为演示与测试原创合成，不包含任何第三方作品，可在本项目内外自由用于阅读与测试。\n\n"
                "- 8 本 TXT + 3 本简易 EPUB（另加本 README，共 12 个文件）\n- 文件名按解析器约定「书名 - 作者」命名，例如 `云端邮差 - 星流书阁示例组.txt`\n- 覆盖分章、短篇、连续章节与中文排版\n- 生成命令：`python scripts/make_sample_library.py`\n")
    print("已生成示例书库：%s（%d 个文件）" % (OUT, len(os.listdir(OUT))))


if __name__ == "__main__":
    main()
