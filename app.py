from flask import Flask, render_template, request, redirect, url_for, flash
import pandas as pd
from pathlib import Path
import sys

# Import from the other file (note: filename should be import_pdfplumber.py)
try:
    from script import extract_text_from_pdf, extract_sections, SECTION_PATTERNS, HYMN_PATTERNS
except ImportError as e:
    print(f"Error importing: {e}")
    sys.exit(1)

app = Flask(__name__)
app.secret_key = 'your-secret-key-here'  # Needed for flash messages

# Create necessary directories
Path('orders').mkdir(exist_ok=True)
Path('templates').mkdir(exist_ok=True)

@app.route('/')
def index():
    try:
        # Read the CSV file
        df = pd.read_csv('worship_schedule.csv')
        # Convert DataFrame to list of dictionaries for easier template rendering
        orders = df.to_dict('records')
    except FileNotFoundError:
        # Create empty CSV if it doesn't exist
        orders = []
        df = pd.DataFrame()
        df.to_csv('worship_schedule.csv', index=False)
    
    return render_template('index.html', orders=orders)

@app.route('/upload', methods=['POST'])
def upload():
    if 'file' not in request.files:
        flash('No file uploaded')
        return redirect(url_for('index'))
    
    file = request.files['file']
    if file.filename == '':
        flash('No file selected')
        return redirect(url_for('index'))
    
    if file and file.filename.endswith('.pdf'):
        try:
            # Save the uploaded file temporarily
            temp_path = Path('orders') / file.filename
            file.save(temp_path)
            
            # Process the PDF
            print(f"Processing {file.filename}...")
            text = extract_text_from_pdf(temp_path)
            data = extract_sections(text, SECTION_PATTERNS, HYMN_PATTERNS, temp_path)
            
            # Update the CSV
            try:
                df = pd.read_csv('worship_schedule.csv')
            except (FileNotFoundError, pd.errors.EmptyDataError):
                df = pd.DataFrame()
            
            df = pd.concat([df, pd.DataFrame([data])], ignore_index=True)
            df.to_csv('worship_schedule.csv', index=False)
            
            print(f"Successfully processed {file.filename}")
            flash(f'Successfully uploaded and processed {file.filename}')
            
            # Clean up (optional - comment out if you want to keep the PDFs)
            # temp_path.unlink()
            
        except Exception as e:
            print(f"Error processing file: {e}")
            flash(f'Error processing file: {str(e)}')
    else:
        flash('Please upload a PDF file')
    
    return redirect(url_for('index'))

if __name__ == '__main__':
    print("Starting Flask app...")
    print("Make sure index.html is in the 'templates' folder")
    app.run(debug=True, host='0.0.0.0', port=5000)