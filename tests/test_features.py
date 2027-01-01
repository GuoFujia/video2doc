from video2doc.model import Block
from video2doc.merge import merge_blocks
from video2doc.export import export_document
from video2doc.cli import main
from pathlib import Path
from zipfile import ZipFile


def test_exports_structure(tmp_path):
    blocks = [Block('heading', (0,0,1000,1000), '章', level=1),
              Block('heading', (0,0,1000,1000), '节', level=3),
              Block('table', (0,0,1000,1000), '| A | B |\n|---|---|\n| 中 | EN |'),
              Block('list', (0,0,1000,1000), '- first\n- second')]
    export_document(tmp_path, blocks, {}, docx=True)
    page = (tmp_path/'document.html').read_text(encoding='utf8')
    assert '<h1>章</h1>' in page and '<h3>节</h3>' in page
    assert '<table>' in page and '<ul>' in page
    with ZipFile(tmp_path/'document.docx') as archive:
        xml = archive.read('word/document.xml').decode()
        assert '中' in xml and 'Heading3' in xml and '<w:tbl>' in xml


def test_html_does_not_embed_remote_image(tmp_path):
    export_document(tmp_path, [Block('paragraph',(0,0,1000,1000), '![x](https://example.org/track.png)')], {})
    assert '<img' not in (tmp_path/'document.html').read_text(encoding='utf8')


def test_time_range(tmp_path):
    import cv2
    import numpy as np
    from video2doc.frames import select_frames
    path = tmp_path/'sample.avi'
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 10, (320,240))
    assert writer.isOpened()
    for i in range(40):
        writer.write(np.full((240,320,3), 255 if i < 20 else 0, np.uint8))
    writer.release()
    frames = list(select_frames(path, start=2, duration=1))
    assert len(frames) == 1 and frames[0].timestamp == 2

def test_scroll_alignment_with_grouped_lists_and_clipped_paragraphs():
    box = (0,0,1000,1000)
    existing = [Block('paragraph',box,'这是一个足够长的跨屏段落内容，后面还有更多文字。'), Block('list',box,'- 第一个列表项目内容\n- 第二个列表项目内容')]
    incoming = [Block('paragraph',box,'足够长的跨屏段落内容，后面还有更多文字。'), Block('list',box,'• 第一个列表项目内容'),Block('list',box,'• 第二个列表项目内容'),Block('paragraph',box,'新增内容')]
    result = merge_blocks(existing,incoming)
    assert len(result) == 4 and result[-1].text == '新增内容'


def test_clipped_tail_replaced_by_complete_text():
    box = (0,0,1000,1000)
    prefix = '这是跨屏识别时需要保留的足够长的段落开头'
    result = merge_blocks([Block('paragraph',box,prefix)], [Block('paragraph',box,prefix+'，完整的结尾。')])
    assert len(result) == 1 and result[0].text.endswith('完整的结尾。')

def test_recent_tail_wins_over_repeated_section_template():
    box=(0,0,1000,1000)
    p=lambda s: Block('paragraph',box,s)
    existing=[p('重复标题'),p('相似的长段落文字，这个模板之前出现过一次。'),p('上一段已结束。'),p('这是当前屏幕末尾的段落，有足够多的文字作为定位依据。')]
    incoming=[p('这是当前屏幕末尾的段落，有足够多的文字作为定位依据。'),p('重复标题'),p('相似的长段落文字，这个模板之前出现过一次。'),p('新内容')]
    result=merge_blocks(existing,incoming)
    assert result[-1].text=='新内容' and len(result)==7


def test_heading_newly_visible_between_anchors():
    box=(0,0,1000,1000)
    a=Block('paragraph',box,'这是一个开始的段落，有足够多的文字来确认内容。')
    b=Block('paragraph',box,'这是一个末尾的段落，有足够多的文字来确认内容。')
    result=merge_blocks([a,b],[a,Block('heading',box,'新增的标题'),b])
    assert len(result)==3 and result[1].kind=='heading'

def test_zero_area_edge_block_does_not_abort_frame():
    import json
    import pytest
    from video2doc.model import parse_blocks
    payload={'blocks':[{'kind':'paragraph','bbox':[0,0,1000,900],'text':'可见正文'}, {'kind':'heading','bbox':[20,1000,980,1000],'text':'画面外下一标题'}]}
    with pytest.warns(UserWarning,match='zero-area'):
        blocks=parse_blocks(json.dumps(payload))
    assert len(blocks)==1 and blocks[0].text=='可见正文'
    payload['blocks'][1]['bbox']=[20,500,980,500]
    with pytest.raises(ValueError):
        parse_blocks(json.dumps(payload))
