"""
Convert protocol template BaseModel to DOCX format
Handles Para → SubSection → Section → ClinicalTrialProtocol conversion to Word document
"""

import os
import logging
from typing import List, Optional, Any
from io import BytesIO
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from my_trials.generate.new_doc.doc_models import (
    ClinicalTrialProtocol,
    Para,
    SubSection,
    ImageElement,
    TableElement
)

logger = logging.getLogger(__name__)


_bookmark_id_counter = 0


def add_bookmark(paragraph, bookmark_name):
    """Add a bookmark to a paragraph for TOC hyperlinks"""
    global _bookmark_id_counter
    _bookmark_id_counter += 1
    bookmark_id = str(_bookmark_id_counter)

    tag = paragraph._p
    start = OxmlElement('w:bookmarkStart')
    start.set(qn('w:id'), bookmark_id)
    start.set(qn('w:name'), bookmark_name)
    tag.append(start)
    
    end = OxmlElement('w:bookmarkEnd')
    end.set(qn('w:id'), bookmark_id)
    tag.append(end)


def add_hyperlink_to_bookmark(paragraph, text, bookmark_name):
    """Add a hyperlink to a bookmark in TOC"""
    # For internal bookmark links, we don't need a relationship
    # The anchor attribute is sufficient
    
    hyperlink = OxmlElement('w:hyperlink')
    hyperlink.set(qn('w:anchor'), bookmark_name)
    
    new_run = OxmlElement('w:r')
    rPr = OxmlElement('w:rPr')
    
    # Hyperlink styling
    color = OxmlElement('w:color')
    color.set(qn('w:val'), '0563C1')
    rPr.append(color)
    
    u = OxmlElement('w:u')
    u.set(qn('w:val'), 'single')
    rPr.append(u)
    
    new_run.append(rPr)
    new_run.text = text
    hyperlink.append(new_run)
    
    paragraph._p.append(hyperlink)


def add_page_break(doc):
    """Add a page break"""
    doc.add_page_break()


def add_horizontal_line(doc):
    """Add a horizontal line separator"""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(6)
    
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '6')
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), 'auto')
    pBdr.append(bottom)
    pPr.append(pBdr)


def create_cover_page(doc, protocol: ClinicalTrialProtocol):
    """Create a professional cover page similar to pharmaceutical standards (Novartis style) - fits on single page"""
    
    # SPONSOR/ORGANIZATION NAME at top
    sponsor_para = doc.add_paragraph(protocol.sponsor)
    sponsor_format = sponsor_para.paragraph_format
    sponsor_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sponsor_format.space_before = Pt(6)
    sponsor_format.space_after = Pt(3)
    sponsor_run = sponsor_para.runs[0]
    sponsor_run.font.size = Pt(18)
    sponsor_run.font.bold = True
    sponsor_run.font.name = 'Calibri'
    
    # Top line separator
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(12)
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '24')
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), '000000')
    pBdr.append(bottom)
    pPr.append(pBdr)
    
    # Add minimal spacing
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    
    # CLINICAL DEVELOPMENT / THERAPEUTIC AREA
    dev_para = doc.add_paragraph("Clinical Development")
    dev_format = dev_para.paragraph_format
    dev_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    dev_format.space_before = Pt(0)
    dev_format.space_after = Pt(6)
    dev_run = dev_para.runs[0]
    dev_run.font.size = Pt(13)
    dev_run.font.name = 'Calibri'
    
    # COMPOUND/PRODUCT IDENTIFIER
    if protocol.ind_number:
        compound_para = doc.add_paragraph(protocol.ind_number)
        compound_format = compound_para.paragraph_format
        compound_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        compound_format.space_before = Pt(0)
        compound_format.space_after = Pt(6)
        compound_run = compound_para.runs[0]
        compound_run.font.size = Pt(13)
        compound_run.font.bold = True
        compound_run.font.name = 'Calibri'
    
    # PROTOCOL IDENTIFIER
    protocol_id_para = doc.add_paragraph(f"Clinical Trial Protocol {protocol.protocol_number}")
    protocol_id_format = protocol_id_para.paragraph_format
    protocol_id_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    protocol_id_format.space_before = Pt(0)
    protocol_id_format.space_after = Pt(12)
    protocol_id_run = protocol_id_para.runs[0]
    protocol_id_run.font.size = Pt(12)
    protocol_id_run.font.name = 'Calibri'
    
    # STUDY TITLE - Prominent but compressed
    title = doc.add_paragraph(protocol.study_title)
    title_format = title.paragraph_format
    title_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_format.space_before = Pt(6)
    title_format.space_after = Pt(12)
    title_format.line_spacing = 1.3
    title_run = title.runs[0]
    title_run.font.size = Pt(18)
    title_run.font.bold = True
    title_run.font.name = 'Calibri'
    
    # Minimal spacing before document details
    doc.add_paragraph().paragraph_format.space_after = Pt(3)
    
    # DOCUMENT METADATA - Left-aligned label/value pairs
    doc_metadata = [
        ("Document type:", "Clinical Trial Protocol"),
        ("Version number:", protocol.protocol_version),
        ("Protocol date:", protocol.protocol_date.strftime("%d-%b-%Y").upper()),
    ]
    
    for label, value in doc_metadata:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.left_indent = Inches(0.5)
        
        # Add label
        label_run = p.add_run(label)
        label_run.font.bold = True
        label_run.font.size = Pt(11)
        label_run.font.name = 'Calibri'
        
        # Add spacing
        p.add_run("  ")
        
        # Add value
        value_run = p.add_run(value)
        value_run.font.size = Pt(11)
        value_run.font.name = 'Calibri'
    
    # Minimal spacing before footer (push to bottom)
    p_space = doc.add_paragraph()
    p_space.paragraph_format.space_after = Pt(0)
    
    # FOOTER NOTICE - Confidentiality and property statement - compressed
    footer_heading = doc.add_paragraph("Property of " + protocol.sponsor)
    footer_heading_format = footer_heading.paragraph_format
    footer_heading_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_heading_format.space_before = Pt(12)
    footer_heading_format.space_after = Pt(2)
    footer_heading_run = footer_heading.runs[0]
    footer_heading_run.font.size = Pt(11)
    footer_heading_run.font.bold = True
    footer_heading_run.font.name = 'Calibri'
    
    footer_conf = doc.add_paragraph("Confidential")
    footer_conf_format = footer_conf.paragraph_format
    footer_conf_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_conf_format.space_before = Pt(0)
    footer_conf_format.space_after = Pt(2)
    footer_conf_run = footer_conf.runs[0]
    footer_conf_run.font.size = Pt(11)
    footer_conf_run.font.name = 'Calibri'
    
    footer_text = doc.add_paragraph(
        "May not be used, divulged, published, or otherwise disclosed without the consent of " + protocol.sponsor
    )
    footer_text_format = footer_text.paragraph_format
    footer_text_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_text_format.space_before = Pt(0)
    footer_text_format.space_after = Pt(0)
    footer_text_format.line_spacing = 1.0
    footer_text_run = footer_text.runs[0]
    footer_text_run.font.size = Pt(10)
    footer_text_run.font.italic = True
    footer_text_run.font.name = 'Calibri'
    
    # Page break after cover
    doc.add_page_break()


def create_toc_entry(doc, text: str, bookmark_name: str, level: int = 0):
    """Create a TOC entry with hyperlink to bookmark"""
    p = doc.add_paragraph()
    
    # Indentation based on level
    p.paragraph_format.left_indent = Inches(level * 0.5)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.0
    
    # Add hyperlink
    add_hyperlink_to_bookmark(p, text, bookmark_name)
    
    return p


def add_table_to_doc(doc, table_element: TableElement):
    """Add a table to the document with proper styling"""
    try:
        # Create table
        num_rows = len(table_element.rows) + (1 if table_element.headers else 0)
        num_cols = len(table_element.headers) if table_element.headers else (len(table_element.rows[0]) if table_element.rows else 1)
        
        table = doc.add_table(rows=num_rows, cols=num_cols)
        table.style = 'Light Grid Accent 1'
        
        # Add headers
        if table_element.headers:
            header_cells = table.rows[0].cells
            for idx, header_text in enumerate(table_element.headers):
                cell = header_cells[idx]
                cell.text = header_text
                
                # Style header
                for paragraph in cell.paragraphs:
                    for run in paragraph.runs:
                        run.font.bold = True
                        run.font.size = Pt(11)
                
                # Add gray shading to header
                shading_elm = OxmlElement('w:shd')
                shading_elm.set(qn('w:fill'), 'D9D9D9')
                cell._element.get_or_add_tcPr().append(shading_elm)
        
        # Add data rows
        start_row = 1 if table_element.headers else 0
        for row_idx, row_data in enumerate(table_element.rows):
            cells = table.rows[start_row + row_idx].cells
            for col_idx, cell_text in enumerate(row_data):
                cells[col_idx].text = cell_text
        
        # Add caption if present
        if table_element.caption:
            caption_para = doc.add_paragraph(table_element.caption)
            caption_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            caption_para.runs[0].font.italic = True
            caption_para.runs[0].font.size = Pt(10)
            caption_para.paragraph_format.space_after = Pt(12)
        
        # Add footnotes if present
        if table_element.footnotes:
            for footnote in table_element.footnotes:
                footnote_para = doc.add_paragraph(footnote)
                footnote_para.runs[0].font.size = Pt(9)
                footnote_para.runs[0].font.italic = True
                footnote_para.paragraph_format.space_after = Pt(3)
        
    except Exception as e:
        logger.error(f"Error adding table: {str(e)}")
        # Add placeholder text on error
        doc.add_paragraph(f"[Table: {table_element.caption or 'Data table'}]")


def add_image_to_doc(doc, image_element: ImageElement):
    """Add an image to the document"""
    image_added = False
    
    try:
        if image_element.image_path:
            # Check if file exists before trying to add it
            if os.path.exists(image_element.image_path) and os.path.isfile(image_element.image_path):
                # Add image from path
                para = doc.add_paragraph()
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = para.add_run()
                
                width = Inches(image_element.width / 96) if image_element.width else Inches(5)
                run.add_picture(image_element.image_path, width=width)
                image_added = True
            else:
                # File doesn't exist - add placeholder text
                placeholder_text = f"[Image placeholder: {image_element.image_path}]"
                if image_element.caption:
                    placeholder_text = f"[Image: {image_element.caption}]"
                doc.add_paragraph(placeholder_text)
        
        elif image_element.image_data:
            # Validate that image_data is bytes, not string
            if isinstance(image_element.image_data, (bytes, bytearray)):
                # Add image from bytes
                para = doc.add_paragraph()
                para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = para.add_run()
                
                width = Inches(image_element.width / 96) if image_element.width else Inches(5)
                image_stream = BytesIO(image_element.image_data)
                run.add_picture(image_stream, width=width)
                image_added = True
            else:
                # image_data is not bytes - add placeholder
                logger.warning(f"image_data is {type(image_element.image_data)}, not bytes. Skipping image.")
                doc.add_paragraph(f"[Image: {image_element.caption or 'Invalid image data'}]")
        
        # Add caption if image was successfully added
        if image_added and image_element.caption:
            caption_para = doc.add_paragraph(image_element.caption)
            caption_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            caption_para.runs[0].font.italic = True
            caption_para.runs[0].font.size = Pt(10)
            caption_para.paragraph_format.space_after = Pt(12)
        
    except Exception as e:
        logger.error(f"Error adding image: {str(e)}")
        # Add placeholder on error
        doc.add_paragraph(f"[Figure: {image_element.caption or image_element.alt_text or 'Image'}]")


def add_paragraph_to_doc(doc, para: Para):
    """Add a Para element to the document"""
    # Add title if present
    if para.title:
        title_para = doc.add_paragraph(para.title)
        title_para.style = 'Heading 3'
        title_para.paragraph_format.space_before = Pt(12)
        title_para.paragraph_format.space_after = Pt(6)
    
    # Add content
    if para.content:
        content_para = doc.add_paragraph(para.content)
        content_para.paragraph_format.line_spacing = 1.0
        content_para.paragraph_format.space_after = Pt(0)
        content_para.paragraph_format.first_line_indent = Inches(0.3)
        
        # Handle list formatting
        if para.is_bulleted_list:
            content_para.style = 'List Bullet'
        elif para.is_numbered_list:
            content_para.style = 'List Number'
        
        # Handle indentation
        if para.indent_level > 0:
            content_para.paragraph_format.left_indent = Inches(para.indent_level * 0.5)
    
    # Add images
    for image in para.images:
        add_image_to_doc(doc, image)
    
    # Add tables
    for table in para.tables:
        add_table_to_doc(doc, table)


def add_subsection_to_doc(doc, subsection: SubSection):
    """Add a SubSection to the document"""
    # Add subsection title if present
    if subsection.title:
        title_text = f"{subsection.number}. {subsection.title}" if subsection.number else subsection.title
        title_para = doc.add_paragraph(title_text)
        title_para.style = 'Heading 2'
        title_para.paragraph_format.space_before = Pt(18)
        title_para.paragraph_format.space_after = Pt(6)
        
        # Add bookmark for TOC
        if subsection.number:
            bookmark_name = f"subsection_{subsection.number.replace('.', '_')}"
            add_bookmark(title_para, bookmark_name)
    
    # Add all paragraphs in the subsection
    for para in subsection.paragraphs:
        add_paragraph_to_doc(doc, para)


def create_document_header(doc, protocol: ClinicalTrialProtocol):
    """Create the document header with protocol metadata"""
    # Title
    title = doc.add_paragraph(protocol.study_title)
    title.style = 'Title'
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    
    # Add horizontal line
    add_horizontal_line(doc)
    
    # Metadata table
    doc.add_paragraph("Document Information", style='Heading 2')
    
    metadata_table = doc.add_table(rows=0, cols=2)
    metadata_table.style = 'Light Grid Accent 1'
    
    # Add metadata rows
    metadata_items = [
        ("Protocol Number", protocol.protocol_number),
        ("Protocol Version", protocol.protocol_version),
        ("Protocol Date", protocol.protocol_date.strftime("%B %d, %Y")),
        ("Sponsor", protocol.sponsor),
    ]
    
    if protocol.ind_number:
        metadata_items.append(("IND Number", protocol.ind_number))
    if protocol.principal_investigator:
        metadata_items.append(("Principal Investigator", protocol.principal_investigator))
    
    for label, value in metadata_items:
        row_cells = metadata_table.add_row().cells
        row_cells[0].text = label
        row_cells[1].text = str(value)
        
        # Bold the label
        row_cells[0].paragraphs[0].runs[0].font.bold = True
        
        # Gray shading for label column
        shading_elm = OxmlElement('w:shd')
        shading_elm.set(qn('w:fill'), 'F0F0F0')
        row_cells[0]._element.get_or_add_tcPr().append(shading_elm)
    
    add_horizontal_line(doc)


def create_table_of_contents(doc, protocol: ClinicalTrialProtocol):
    """Create a professional and clean table of contents"""
    # Add minimal spacing at top
    doc.add_paragraph().paragraph_format.space_after = Pt(6)
    
    # Simple underlined heading
    toc_heading = doc.add_paragraph("TABLE OF CONTENTS")
    toc_format = toc_heading.paragraph_format
    toc_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc_format.space_before = Pt(0)
    toc_format.space_after = Pt(18)
    toc_run = toc_heading.runs[0]
    toc_run.font.size = Pt(18)
    toc_run.font.bold = True
    toc_run.font.name = 'Calibri'
    
    # Underline
    pPr = toc_heading._element.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '12')
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), '404040')  # Dark gray
    pBdr.append(bottom)
    pPr.append(pBdr)
    
    # Create TOC entries with improved styling
    for idx, section in enumerate(protocol.get_all_sections(), 1):
        # Section entry
        section_title = f"{idx}. {section.section_title}"
        bookmark_name = f"section_{idx}"
        
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0)
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.0
        
        add_hyperlink_to_bookmark(p, section_title, bookmark_name)
        
        # Style section TOC entry
        for run in p.runs:
            run.font.size = Pt(12)
            run.font.bold = True
            run.font.name = 'Calibri'
        
        # Subsection entries with indentation
        for subsection in section.get_all_subsections():
            if subsection.title and subsection.number:
                subsection_title = f"{subsection.number}. {subsection.title}"
                sub_bookmark_name = f"subsection_{subsection.number.replace('.', '_')}"
                
                p_sub = doc.add_paragraph()
                p_sub.paragraph_format.left_indent = Inches(0.3)
                p_sub.paragraph_format.space_before = Pt(0)
                p_sub.paragraph_format.space_after = Pt(2)
                p_sub.paragraph_format.line_spacing = 1.0
                
                add_hyperlink_to_bookmark(p_sub, subsection_title, sub_bookmark_name)
                
                # Style subsection TOC entry
                for run in p_sub.runs:
                    run.font.size = Pt(11)
                    run.font.name = 'Calibri'
    
    add_page_break(doc)


def protocol_to_docx(protocol: ClinicalTrialProtocol) -> bytes:
    """
    Convert a ClinicalTrialProtocol BaseModel to DOCX bytes
    
    Args:
        protocol: ClinicalTrialProtocol instance with populated data
        
    Returns:
        DOCX file as bytes
    """
    doc = Document()
    
    # Set default font
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Calibri'
    font.size = Pt(11)
    
    # Create professional cover page
    create_cover_page(doc, protocol)
    logger.info("Created professional cover page")
    
    # Create table of contents on new page with better design
    create_table_of_contents(doc, protocol)
    logger.info("Created table of contents")
    
    # Add all sections
    for idx, section in enumerate(protocol.get_all_sections(), 1):
        # Add section heading
        section_heading = doc.add_paragraph(f"{idx}. {section.section_title}")
        section_heading.style = 'Heading 1'
        section_heading.paragraph_format.space_before = Pt(24)
        section_heading.paragraph_format.space_after = Pt(12)
        
        # Add bookmark for TOC
        bookmark_name = f"section_{idx}"
        add_bookmark(section_heading, bookmark_name)
        
        # Add all subsections
        for subsection in section.get_all_subsections():
            add_subsection_to_doc(doc, subsection)
        
        # Add page break after each section
        add_page_break(doc)
    
    # Save to bytes
    doc_bytes = BytesIO()
    doc.save(doc_bytes)
    doc_bytes.seek(0)
    
    return doc_bytes.read()
