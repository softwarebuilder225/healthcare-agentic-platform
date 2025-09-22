import re
from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.shared import OxmlElement, qn
import io


def format_document_output(content: str, output_format: str) -> tuple[bytes, str]:
    """Format the generated content based on requested output format"""
    try:
        if output_format.lower() == "docx":
            # Create Word document from markdown content
            doc_bytes = create_word_document(content)
            return doc_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            
        else:  # Default to markdown
            return content.encode('utf-8'), "text/markdown"
            
    except Exception as e:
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
    
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        
        if not line:
            # Empty line - add paragraph break if not already added
            if i > 0 and lines[i-1].strip():
                doc.add_paragraph()
            i += 1
            continue
        
        # Handle headers
        if line.startswith('# '):
            add_heading(doc, line[2:], 1)
        elif line.startswith('## '):
            add_heading(doc, line[3:], 2)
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


def setup_document_styles(doc):
    """Setup custom styles for the document"""
    styles = doc.styles
    
    # Create custom paragraph style
    try:
        normal_style = styles['Normal']
        normal_font = normal_style.font
        normal_font.name = 'Arial'
        normal_font.size = Pt(12)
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
    # Ensure Arial font for headings
    for run in heading.runs:
        run.font.name = 'Arial'
    return heading


def add_formatted_paragraph(doc, text):
    """Add a formatted paragraph with markdown formatting"""
    paragraph = doc.add_paragraph()
    
    # Handle bold and italic formatting
    parts = re.split(r'(\*\*.*?\*\*|\*.*?\*)', text)
    
    for part in parts:
        if part.startswith('**') and part.endswith('**'):
            # Bold text
            run = paragraph.add_run(part[2:-2])
            run.bold = True
            run.font.name = 'Arial'
        elif part.startswith('*') and part.endswith('*'):
            # Italic text
            run = paragraph.add_run(part[1:-1])
            run.italic = True
            run.font.name = 'Arial'
        else:
            # Normal text
            if part:  # Only add non-empty parts
                run = paragraph.add_run(part)
                run.font.name = 'Arial'
    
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
    table.style = 'Table Grid'
    
    # Add header
    header_row = table.rows[0]
    for i, header_text in enumerate(header_cells):
        if i < len(header_row.cells):
            cell = header_row.cells[i]
            cell.text = header_text
            # Make header bold - Ensure Arial font
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.font.bold = True
                    run.font.name = 'Arial'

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
    
    # Add paragraph after table
    doc.add_paragraph()