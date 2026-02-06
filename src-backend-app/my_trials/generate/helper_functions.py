import re
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.shared import OxmlElement, qn
from docx.oxml.ns import qn as qn_ns
from docx.oxml import parse_xml
import io


def format_document_output(content: str, output_format: str) -> tuple[bytes, str]:
    """Format the generated content based on requested output format"""
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        if output_format.lower() == "docx":
            # Create Word document from markdown content
            logger.info(f"Creating Word document from markdown content (length: {len(content)} chars)")
            doc_bytes = create_word_document(content)
            logger.info(f"Word document created successfully (size: {len(doc_bytes)} bytes)")
            return doc_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            
        else:  # Default to markdown
            return content.encode('utf-8'), "text/markdown"
            
    except Exception as e:
        logger.error(f"Error in format_document_output: {str(e)}", exc_info=True)
        raise Exception(f"Error formatting document: {str(e)}")


def create_word_document(markdown_content: str) -> bytes:
    """Create a Word document from markdown content"""
    doc = Document()
    
    # Set document margins
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
    
    # Define styles
    setup_document_styles(doc)
    
    # Parse markdown content and add to document
    lines = markdown_content.split('\n')
    current_table = None
    in_table = False
    section_count = 0  # Track major sections for page breaks
    
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        
        if not line:
            # Empty line - add paragraph break if not already added
            if i > 0 and lines[i-1].strip():
                doc.add_paragraph()
            i += 1
            continue
        
        # Handle horizontal lines/separators
        if line == '---' or line.startswith('---'):
            add_horizontal_line(doc)
            i += 1
            continue
        
        # Handle headers
        if line.startswith('# '):
            add_heading(doc, line[2:], 1)
        elif line.startswith('## '):
            # Add page break before major sections (except first section and table of contents)
            heading_text = line[3:]
            if section_count > 0 and not heading_text.upper().startswith('TABLE OF CONTENTS') and not heading_text.upper().startswith('DOCUMENT INFORMATION'):
                add_page_break(doc)
            add_heading(doc, heading_text, 2)
            section_count += 1
        elif line.startswith('### '):
            add_heading(doc, line[4:], 3)
        elif line.startswith('#### '):
            add_heading(doc, line[5:], 4)
        
        # Handle tables
        elif '|' in line and not in_table:
            # Start of table
            table_lines = []
            j = i
            while j < len(lines) and '|' in lines[j]:
                table_lines.append(lines[j])
                j += 1
            
            if len(table_lines) >= 2:  # At least header and separator
                add_table_from_markdown(doc, table_lines)
                i = j
                continue
        
        # Handle lists
        elif line.startswith('- ') or line.startswith('* '):
            list_items = []
            j = i
            while j < len(lines) and (lines[j].strip().startswith('- ') or lines[j].strip().startswith('* ')):
                list_items.append(lines[j].strip()[2:])
                j += 1
            
            add_bulleted_list(doc, list_items)
            i = j
            continue
            
        elif re.match(r'^\d+\. ', line):
            list_items = []
            j = i
            while j < len(lines) and re.match(r'^\d+\. ', lines[j].strip()):
                item = re.sub(r'^\d+\. ', '', lines[j].strip())
                list_items.append(item)
                j += 1
            
            add_numbered_list(doc, list_items)
            i = j
            continue
        
        # Regular paragraph
        else:
            add_formatted_paragraph(doc, line)
        
        i += 1
    
    # Save to bytes
    doc_io = io.BytesIO()
    doc.save(doc_io)
    doc_io.seek(0)
    return doc_io.getvalue()


def add_horizontal_line(doc):
    """Add a horizontal line (border) to the document"""
    paragraph = doc.add_paragraph()
    p = paragraph._element
    pPr = p.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    
    # Add bottom border
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '12')  # Size in 1/8 pt
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), '808080')  # Gray color
    pBdr.append(bottom)
    pPr.append(pBdr)
    return paragraph


def add_page_break(doc):
    """Add a page break to the document"""
    paragraph = doc.add_paragraph()
    run = paragraph.add_run()
    run.add_break(WD_BREAK.PAGE)
    return paragraph


def setup_document_styles(doc):
    """Setup custom styles for the document"""
    styles = doc.styles
    
    # Create custom paragraph style with reduced line spacing
    try:
        normal_style = styles['Normal']
        normal_font = normal_style.font
        normal_font.name = 'Arial'
        normal_font.size = Pt(11)
        
        # Set tight line spacing
        normal_paragraph = normal_style.paragraph_format
        normal_paragraph.line_spacing = 1.0
        normal_paragraph.space_after = Pt(0)  # No space after paragraphs
        normal_paragraph.space_before = Pt(0)

    except:
        pass
    
    # Create custom heading styles
    heading_configs = [
        ('Heading 1', 18, True),
        ('Heading 2', 16, True),
        ('Heading 3', 14, True),
        ('Heading 4', 12, True)
    ]
    
    for style_name, size, bold in heading_configs:
        try:
            heading_style = styles[style_name]
            heading_font = heading_style.font
            heading_font.name = 'Arial'
            heading_font.size = Pt(size)
            heading_font.bold = bold
        except:
            pass


def add_heading(doc, text, level):
    """Add a heading to the document"""
    heading = doc.add_heading(text, level)
    heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
    
    # Set tight line spacing
    heading.paragraph_format.line_spacing = 1.0
    heading.paragraph_format.space_after = Pt(6)
    heading.paragraph_format.space_before = Pt(6)
    heading.paragraph_format.first_line_indent = Pt(0)  # No indent for headings
    
    # Ensure Arial font for headings
    for run in heading.runs:
        run.font.name = 'Arial'
    return heading


def add_formatted_paragraph(doc, text):
    """Add a formatted paragraph with markdown formatting"""
    paragraph = doc.add_paragraph()
    
    # Set tight line spacing and add first-line indent
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.first_line_indent = Inches(0.3)
    
    # Handle bold and italic formatting
    parts = re.split(r'(\*\*.*?\*\*|\*.*?\*)', text)
    
    for part in parts:
        if part.startswith('**') and part.endswith('**'):
            # Bold text
            run = paragraph.add_run(part[2:-2])
            run.bold = True
            run.font.name = 'Arial'
            run.font.size = Pt(11)
        elif part.startswith('*') and part.endswith('*'):
            # Italic text
            run = paragraph.add_run(part[1:-1])
            run.italic = True
            run.font.name = 'Arial'
            run.font.size = Pt(11)
        else:
            # Normal text
            if part:  # Only add non-empty parts
                run = paragraph.add_run(part)
                run.font.name = 'Arial'
                run.font.size = Pt(11)
    
    return paragraph


def add_bulleted_list(doc, items):
    """Add a bulleted list to the document"""
    for item in items:
        paragraph = doc.add_paragraph(style='List Bullet')
        # Handle formatting in list items
        add_formatted_text_to_paragraph(paragraph, item)


def add_numbered_list(doc, items):
    """Add a numbered list to the document"""
    for item in items:
        paragraph = doc.add_paragraph(style='List Number')
        add_formatted_text_to_paragraph(paragraph, item)


def add_formatted_text_to_paragraph(paragraph, text):
    """Add formatted text to an existing paragraph"""
    parts = re.split(r'(\*\*.*?\*\*|\*.*?\*)', text)
    
    for part in parts:
        if part.startswith('**') and part.endswith('**'):
            run = paragraph.add_run(part[2:-2])
            run.bold = True
            run.font.name = 'Arial'
        elif part.startswith('*') and part.endswith('*'):
            run = paragraph.add_run(part[1:-1])
            run.italic = True
            run.font.name = 'Arial'
        else:
            if part:
                run = paragraph.add_run(part)
                run.font.name = 'Arial'


def add_table_from_markdown(doc, table_lines):
    """Create a table from markdown table syntax"""
    if len(table_lines) < 2:
        return
    
    # Parse header
    header_cells = [cell.strip() for cell in table_lines[0].split('|')[1:-1]]  # Remove empty first/last
    
    # Skip separator line (index 1)
    data_rows = []
    for line in table_lines[2:]:
        if line.strip():
            row_cells = [cell.strip() for cell in line.split('|')[1:-1]]
            if row_cells:  # Only add non-empty rows
                data_rows.append(row_cells)
    
    if not header_cells or not data_rows:
        return
    
    # Create table
    table = doc.add_table(rows=1 + len(data_rows), cols=len(header_cells))
    table.style = 'Light Grid Accent 1'
    
    # Add header with shading
    header_row = table.rows[0]
    for i, header_text in enumerate(header_cells):
        if i < len(header_row.cells):
            cell = header_row.cells[i]
            cell.text = header_text
            # Make header bold with shading
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.font.bold = True
                    run.font.name = 'Arial'
                    run.font.size = Pt(11)
            
            # Add light gray shading to header
            shading_elm = parse_xml(r'<w:shd xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" w:fill="D9D9D9"/>')
            cell._element.get_or_add_tcPr().append(shading_elm)

    # Add data rows - Ensure Arial font for table data
    for row_idx, row_data in enumerate(data_rows):
        table_row = table.rows[row_idx + 1]
        for col_idx, cell_text in enumerate(row_data):
            if col_idx < len(table_row.cells):
                cell = table_row.cells[col_idx]
                cell.text = cell_text
                # Ensure Arial font for table data
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        run.font.name = 'Arial'
                        run.font.size = Pt(11)
    
    # Add paragraph after table
    doc.add_paragraph()