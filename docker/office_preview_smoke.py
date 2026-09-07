"""Verify installed Writer, Impress and Calc filters without any network resource."""
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'demo'/'chat'))
from docx import Document
from pptx import Presentation
from openpyxl import Workbook
from pypdfium2 import PdfDocument
from office_conversion import convert_office


def main():
    with tempfile.TemporaryDirectory(prefix='office-smoke-') as name:
        root=Path(name)
        word=Document();word.add_paragraph('Word preview 001');word.save(root/'sample.docx')
        slides=Presentation();slides.slides.add_slide(slides.slide_layouts[0]).shapes.title.text='PPT preview';slides.save(root/'sample.pptx')
        book=Workbook();book.active.append(['001',12.5]);book.create_sheet('Second').append(['Second sheet']);book.save(root/'sample.xlsx')
        for extension in ('docx','pptx','xlsx'):
            pdf=convert_office(root/f'sample.{extension}')
            with PdfDocument(str(pdf)) as document:
                texts=()
                for page in document:
                    text_page=page.get_textpage()
                    try:
                        texts=(*texts,text_page.get_text_range())
                    finally:
                        text_page.close()
                        page.close()
            assert texts and any(text.strip() for text in texts)
            if extension=='xlsx':
                assert 'Second sheet' in ''.join(texts)
    print('Offline Word/PPT/Excel preview smoke passed')


if __name__=='__main__':
    main()
