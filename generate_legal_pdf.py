#!/usr/bin/env python3
"""
Generate professional PDF document for lawyer review
Contains all legal documents and risk prevention measures
"""
import os
from datetime import datetime

def generate_legal_pdf():
    """Generate a comprehensive PDF for lawyer review"""
    
    html_content = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>Pingpal Legal Documents - Lawyer Review</title>
    <style>
        @page {{
            size: letter;
            margin: 1in;
        }}
        body {{
            font-family: 'Times New Roman', serif;
            font-size: 11pt;
            line-height: 1.6;
            color: #000;
        }}
        h1 {{
            color: #1a1a1a;
            font-size: 24pt;
            margin-top: 30pt;
            margin-bottom: 15pt;
            border-bottom: 2pt solid #4ec9b0;
            padding-bottom: 10pt;
        }}
        h2 {{
            color: #2d2d30;
            font-size: 18pt;
            margin-top: 25pt;
            margin-bottom: 12pt;
        }}
        h3 {{
            color: #3c3c3c;
            font-size: 14pt;
            margin-top: 20pt;
            margin-bottom: 10pt;
        }}
        .header {{
            text-align: center;
            margin-bottom: 30pt;
            padding-bottom: 20pt;
            border-bottom: 3pt solid #4ec9b0;
        }}
        .header h1 {{
            font-size: 28pt;
            border: none;
            margin: 0;
            padding: 0;
        }}
        .header p {{
            font-size: 12pt;
            color: #666;
            margin: 5pt 0;
        }}
        .section {{
            margin-bottom: 25pt;
            page-break-inside: avoid;
        }}
        .warning {{
            background: #fff3cd;
            border: 1pt solid #ffc107;
            padding: 10pt;
            margin: 15pt 0;
            border-radius: 5pt;
        }}
        .completed {{
            color: #28a745;
            font-weight: bold;
        }}
        .pending {{
            color: #ffc107;
            font-weight: bold;
        }}
        .critical {{
            color: #dc3545;
            font-weight: bold;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin: 15pt 0;
        }}
        th, td {{
            border: 1pt solid #ddd;
            padding: 8pt;
            text-align: left;
        }}
        th {{
            background: #f5f5f5;
            font-weight: bold;
        }}
        .footer {{
            margin-top: 40pt;
            padding-top: 20pt;
            border-top: 1pt solid #ddd;
            font-size: 9pt;
            color: #666;
            text-align: center;
        }}
        ul, ol {{
            margin: 10pt 0;
            padding-left: 25pt;
        }}
        li {{
            margin: 5pt 0;
        }}
        .page-break {{
            page-break-before: always;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1>Pingpal Legal Documents</h1>
        <p><strong>Comprehensive Legal Review Package</strong></p>
        <p>Prepared for: Legal Counsel Review</p>
        <p>Date: {datetime.now().strftime('%B %d, %Y')}</p>
        <p>Jurisdiction: Edmonton, Alberta, Canada</p>
    </div>

    <div class="section">
        <h2>Executive Summary</h2>
        <p>This document contains all legal documents, security measures, and risk prevention implementations for Pingpal, an AI-powered IT support service. The application is designed to automatically diagnose and fix IT issues on users' computers.</p>
        
        <div class="warning">
            <strong>⚠️ IMPORTANT:</strong> This document is a template. All sections marked with [PLACEHOLDER] must be customized before launch. A qualified attorney should review all legal documents, especially liability limitations, dispute resolution clauses, and jurisdiction selection.
        </div>
    </div>

    <div class="section page-break">
        <h2>1. Security Implementation Status</h2>
        <table>
            <tr>
                <th>Security Measure</th>
                <th>Status</th>
                <th>Implementation</th>
            </tr>
            <tr>
                <td>SECRET_KEY Environment Variable</td>
                <td class="completed">✅ Complete</td>
                <td>Moved from hardcoded to .env file</td>
            </tr>
            <tr>
                <td>Password Hashing (bcrypt)</td>
                <td class="completed">✅ Complete</td>
                <td>Upgraded from SHA256 to bcrypt with 12 rounds</td>
            </tr>
            <tr>
                <td>Rate Limiting</td>
                <td class="completed">✅ Complete</td>
                <td>Login: 5/min, Signup: 3/min, API: 30/min</td>
            </tr>
            <tr>
                <td>CSRF Protection</td>
                <td class="completed">✅ Complete</td>
                <td>Flask-WTF CSRF tokens on all forms</td>
            </tr>
            <tr>
                <td>Input Validation</td>
                <td class="completed">✅ Complete</td>
                <td>Email, password, message length validation</td>
            </tr>
            <tr>
                <td>Strong Password Requirements</td>
                <td class="completed">✅ Complete</td>
                <td>8+ chars, uppercase, lowercase, number, special char</td>
            </tr>
            <tr>
                <td>HTTPS/SSL Certificates</td>
                <td class="pending">⏳ Pending</td>
                <td>Requires hosting/deployment</td>
            </tr>
        </table>
    </div>

    <div class="section page-break">
        <h2>2. Terms of Service</h2>
        <p><strong>Location:</strong> /terms route, templates/terms.html</p>
        <p><strong>Status:</strong> Complete - Ready for legal review</p>
        
        <h3>Key Protections:</h3>
        <ul>
            <li><strong>Liability Limitation:</strong> Limited to subscription fee or $100, whichever is greater</li>
            <li><strong>Disclaimers:</strong> Service provided "AS IS" without warranties</li>
            <li><strong>User Responsibilities:</strong> Users acknowledge risks, responsible for backups</li>
            <li><strong>Governing Law:</strong> Province of Alberta, Canada</li>
            <li><strong>Jurisdiction:</strong> Courts of Edmonton, Alberta</li>
            <li><strong>Dispute Resolution:</strong> Good faith negotiation, then binding arbitration (Arbitration Act Alberta)</li>
            <li><strong>Refund Policy:</strong> Pro-rated refunds within 30 days</li>
            <li><strong>Account Termination:</strong> Either party may terminate</li>
        </ul>

        <h3>⚠️ Action Required:</h3>
        <ul>
            <li>Replace [YOUR SUPPORT EMAIL] with actual support email</li>
            <li>Replace [YOUR WEBSITE] with actual website URL</li>
            <li>Review arbitration clause with lawyer</li>
            <li>Verify jurisdiction selection is appropriate</li>
        </ul>
    </div>

    <div class="section page-break">
        <h2>3. Privacy Policy</h2>
        <p><strong>Location:</strong> /privacy route, templates/privacy.html</p>
        <p><strong>Status:</strong> Complete - GDPR/CCPA Compliant</p>
        
        <h3>Compliance Features:</h3>
        <ul>
            <li><strong>GDPR Compliance:</strong> All required user rights included</li>
            <li><strong>CCPA Compliance:</strong> California privacy law compliance</li>
            <li><strong>Data Collection:</strong> Transparent disclosure of all data collected</li>
            <li><strong>Data Usage:</strong> Clear explanation of how data is used</li>
            <li><strong>Data Sharing:</strong> Limited sharing, only with service providers</li>
            <li><strong>Security Measures:</strong> bcrypt, encryption, access controls disclosed</li>
            <li><strong>User Rights:</strong> Access, deletion, portability, objection rights</li>
            <li><strong>Cookie Policy:</strong> Integrated with cookie consent banner</li>
        </ul>

        <h3>User Rights Implemented:</h3>
        <ul>
            <li>✅ Right to Access - Users can request their data</li>
            <li>✅ Right to Deletion - Account deletion feature implemented</li>
            <li>✅ Right to Data Portability - Data export feature implemented</li>
            <li>✅ Right to Object - Users can object to processing</li>
            <li>✅ Right to Withdraw Consent - Cookie consent can be withdrawn</li>
        </ul>

        <h3>⚠️ Action Required:</h3>
        <ul>
            <li>Replace [YOUR SUPPORT EMAIL] with actual support email</li>
            <li>Replace [YOUR WEBSITE] with actual website URL</li>
            <li>Add Data Protection Officer contact if required (EU large-scale processing)</li>
        </ul>
    </div>

    <div class="section page-break">
        <h2>4. Data Retention Policy</h2>
        <p><strong>Location:</strong> /data-retention route, templates/data_retention.html</p>
        <p><strong>Status:</strong> Complete</p>
        
        <h3>Retention Periods:</h3>
        <table>
            <tr>
                <th>Data Type</th>
                <th>Retention Period</th>
                <th>Reason</th>
            </tr>
            <tr>
                <td>Account Information</td>
                <td>While active + 30 days</td>
                <td>Service provision</td>
            </tr>
            <tr>
                <td>Chat History</td>
                <td>90 days</td>
                <td>Support continuity</td>
            </tr>
            <tr>
                <td>Fix History</td>
                <td>1 year, then anonymized</td>
                <td>Analytics</td>
            </tr>
            <tr>
                <td>Payment Records</td>
                <td>7 years</td>
                <td>Legal requirement (tax/accounting)</td>
            </tr>
            <tr>
                <td>System Logs</td>
                <td>30 days</td>
                <td>Security monitoring</td>
            </tr>
        </table>
    </div>

    <div class="section page-break">
        <h2>5. Cookie Consent Implementation</h2>
        <p><strong>Status:</strong> Complete - GDPR Compliant</p>
        
        <h3>Features:</h3>
        <ul>
            <li>✅ Appears on first visit</li>
            <li>✅ Accept/Reject options</li>
            <li>✅ Remembers user choice (localStorage)</li>
            <li>✅ Integrates with Google Analytics (respects consent)</li>
            <li>✅ Links to Privacy Policy</li>
            <li>✅ Mobile-friendly design</li>
        </ul>
    </div>

    <div class="section page-break">
        <h2>6. Risk Prevention Measures</h2>
        
        <h3>6.1 Data Breach Prevention</h3>
        <ul>
            <li>✅ bcrypt password hashing (industry standard)</li>
            <li>✅ SECRET_KEY in environment variables</li>
            <li>✅ Input validation (prevents injection)</li>
            <li>✅ Rate limiting (prevents brute force)</li>
            <li>✅ Privacy Policy (transparency)</li>
            <li>⏳ Database encryption at rest (recommended for production)</li>
            <li>⏳ HTTPS/SSL (required for deployment)</li>
        </ul>

        <h3>6.2 System Damage Liability Prevention</h3>
        <ul>
            <li>✅ Command whitelisting (only safe commands)</li>
            <li>✅ Dangerous pattern blocking (rm -rf /, format, etc.)</li>
            <li>✅ Terms of Service (limits liability)</li>
            <li>✅ Clear warnings in chat interface</li>
            <li>✅ User risk acknowledgment on signup</li>
            <li>✅ Error handling (prevents dangerous commands)</li>
        </ul>

        <h3>6.3 Account Security</h3>
        <ul>
            <li>✅ Strong password requirements (enforced)</li>
            <li>✅ bcrypt password hashing</li>
            <li>✅ Rate limiting (prevents brute force)</li>
            <li>✅ CSRF protection</li>
            <li>✅ Secure session management</li>
            <li>✅ Terms state user responsible for account security</li>
            <li>⏳ Two-factor authentication (future enhancement)</li>
            <li>⏳ Account activity logging (future enhancement)</li>
        </ul>

        <h3>6.4 GDPR/Privacy Law Compliance</h3>
        <ul>
            <li>✅ Privacy Policy (GDPR/CCPA compliant)</li>
            <li>✅ Cookie consent banner</li>
            <li>✅ Data retention policy</li>
            <li>✅ Account deletion feature</li>
            <li>✅ Data export feature</li>
            <li>✅ IP anonymization in analytics</li>
            <li>✅ Privacy by design (minimal data collection)</li>
        </ul>
    </div>

    <div class="section page-break">
        <h2>7. Legal Risks and Mitigation</h2>
        
        <h3>High-Risk Areas Addressed:</h3>
        <table>
            <tr>
                <th>Risk</th>
                <th>Mitigation</th>
                <th>Status</th>
            </tr>
            <tr>
                <td>Data Breach Liability</td>
                <td>Security measures, Privacy Policy, bcrypt</td>
                <td class="completed">✅ Protected</td>
            </tr>
            <tr>
                <td>System Damage Lawsuits</td>
                <td>Terms limit liability, disclaimers, user acknowledgment</td>
                <td class="completed">✅ Protected</td>
            </tr>
            <tr>
                <td>GDPR Violations</td>
                <td>Privacy Policy, cookie consent, user rights</td>
                <td class="completed">✅ Protected</td>
            </tr>
            <tr>
                <td>Account Takeover</td>
                <td>Strong passwords, rate limiting, CSRF protection</td>
                <td class="completed">✅ Protected</td>
            </tr>
            <tr>
                <td>False Advertising</td>
                <td>Realistic claims, disclaimers in Terms</td>
                <td class="completed">✅ Protected</td>
            </tr>
            <tr>
                <td>Payment Disputes</td>
                <td>Clear refund policy in Terms</td>
                <td class="completed">✅ Protected</td>
            </tr>
        </table>
    </div>

    <div class="section page-break">
        <h2>8. Implementation Checklist</h2>
        
        <h3>Before Launch - Must Complete:</h3>
        <ul>
            <li>☐ Replace [YOUR SUPPORT EMAIL] in Terms of Service</li>
            <li>☐ Replace [YOUR SUPPORT EMAIL] in Privacy Policy</li>
            <li>☐ Replace [YOUR WEBSITE] in Privacy Policy</li>
            <li>☐ Review all legal documents with qualified attorney</li>
            <li>☐ Verify jurisdiction (Alberta, Canada) is correct</li>
            <li>☐ Test account deletion functionality</li>
            <li>☐ Test data export functionality</li>
            <li>☐ Test cookie consent banner</li>
            <li>☐ Set up HTTPS/SSL when deploying</li>
            <li>☐ Configure Google Analytics (after site is live)</li>
            <li>☐ Configure Sentry error tracking</li>
        </ul>

        <h3>Recommended Before Launch:</h3>
        <ul>
            <li>☐ Register trademark for "Pingpal" (optional)</li>
            <li>☐ Set up legal entity (LLC/Corp) for business protection</li>
            <li>☐ Get business insurance (errors & omissions)</li>
            <li>☐ Set up data encryption at rest for database</li>
            <li>☐ Implement two-factor authentication</li>
            <li>☐ Add account activity logging</li>
        </ul>
    </div>

    <div class="section page-break">
        <h2>9. Questions for Legal Review</h2>
        
        <h3>Critical Questions:</h3>
        <ol>
            <li><strong>Liability Limitation:</strong> Is limiting liability to subscription fee enforceable in Alberta? Should it be higher?</li>
            <li><strong>Arbitration Clause:</strong> Is binding arbitration appropriate? Should we allow small claims court exceptions?</li>
            <li><strong>Class Action Waiver:</strong> Is this enforceable in Canada? Should it be modified?</li>
            <li><strong>Governing Law:</strong> Is Alberta law the best choice? Should we specify federal vs. provincial?</li>
            <li><strong>GDPR Compliance:</strong> If serving EU users, do we need a Data Protection Officer?</li>
            <li><strong>PIPEDA Compliance:</strong> Are we compliant with Canada's Personal Information Protection and Electronic Documents Act?</li>
            <li><strong>Disclaimers:</strong> Are the disclaimers strong enough? Should we add more?</li>
            <li><strong>Refund Policy:</strong> Is the 30-day refund policy appropriate? Should it be longer/shorter?</li>
        </ol>
    </div>

    <div class="section page-break">
        <h2>10. Canadian-Specific Considerations</h2>
        
        <h3>PIPEDA (Personal Information Protection and Electronic Documents Act)</h3>
        <p>As a Canadian business, Pingpal must comply with PIPEDA:</p>
        <ul>
            <li>✅ Privacy Policy explains data collection (PIPEDA requirement)</li>
            <li>✅ Users can access their data (PIPEDA requirement)</li>
            <li>✅ Users can request corrections (PIPEDA requirement)</li>
            <li>✅ Data retention policy disclosed (PIPEDA requirement)</li>
            <li>✅ Security measures disclosed (PIPEDA requirement)</li>
            <li>⏳ Designate Privacy Officer (recommended for compliance)</li>
        </ul>

        <h3>Alberta-Specific:</h3>
        <ul>
            <li>✅ Jurisdiction set to Alberta courts</li>
            <li>✅ Governing law set to Alberta/Canada</li>
            <li>✅ Arbitration Act (Alberta) referenced</li>
        </ul>
    </div>

    <div class="section">
        <h2>11. Contact Information</h2>
        <p><strong>Business Location:</strong> Edmonton, Alberta, Canada</p>
        <p><strong>Support Email:</strong> [YOUR SUPPORT EMAIL] ⚠️ <strong>TO DO: Add before launch</strong></p>
        <p><strong>Website:</strong> [YOUR WEBSITE] ⚠️ <strong>TO DO: Add before launch</strong></p>
        <p><strong>Legal Counsel:</strong> [TO BE ASSIGNED]</p>
    </div>

    <div class="footer">
        <p><strong>Pingpal Legal Documents - Confidential</strong></p>
        <p>Generated: {datetime.now().strftime('%B %d, %Y at %I:%M %p')}</p>
        <p>This document is for legal review purposes only. Do not distribute publicly.</p>
    </div>
</body>
</html>
    """
    
    # Try to use weasyprint if available, otherwise provide instructions
    try:
        import weasyprint
        pdf_path = 'Pingpal_Legal_Documents_Review.pdf'
        weasyprint.HTML(string=html_content).write_pdf(pdf_path)
        print(f"✅ PDF generated successfully: {pdf_path}")
        return pdf_path
    except ImportError:
        # Create HTML file that can be converted to PDF
        html_path = 'Pingpal_Legal_Documents_Review.html'
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(html_content)
        print(f"✅ HTML file created: {html_path}")
        print("\nTo convert to PDF:")
        print("1. Install WeasyPrint: pip install weasyprint")
        print("2. Or open the HTML file in Chrome and Print to PDF")
        print("3. Or use an online HTML to PDF converter")
        return html_path

if __name__ == '__main__':
    generate_legal_pdf()






