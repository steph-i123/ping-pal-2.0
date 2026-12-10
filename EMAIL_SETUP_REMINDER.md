# Email Setup Reminder - Family Plan Invitations

## ⚠️ TODO: Set Up Email Functionality

### What Needs to Be Done:

When a Family Plan owner adds a new family member, the system should automatically send an email with:
1. **Invite Code** - The unique code to join the Family Plan
2. **Signup Link** - Direct link to the signup page with the invite code pre-filled
3. **Welcome Message** - Instructions on how to create their account

### Current Status:

✅ **Backend Ready:**
- Pending family members system implemented
- Invite codes automatically generated
- Database tables created (`pending_family_members`)
- API endpoint created (`/api/family/add-member`)

⏳ **Email Sending: Pending**
- Email functionality not yet implemented
- Currently, invite codes are displayed in the dashboard
- Account owners must manually share invite codes

### What to Implement:

1. **Choose Email Service:**
   - **Option 1:** SendGrid (recommended for transactional emails)
   - **Option 2:** AWS SES (cost-effective)
   - **Option 3:** Mailgun (developer-friendly)
   - **Option 4:** SMTP (simple, but less reliable)

2. **Email Template:**
   - Subject: "You've been invited to join [Owner Name]'s Pingpal Family Plan"
   - Body should include:
     - Welcome message
     - Invite code (prominently displayed)
     - Signup link: `https://yourdomain.com/signup?invite=INVITE_CODE`
     - Instructions on how to create account
     - What they get (Family Plan access)

3. **Integration Point:**
   - In `app.py`, after `user_database.add_pending_family_member()` succeeds
   - Send email with invite code and signup link
   - Handle email failures gracefully (log error, still show code in dashboard)

### Example Email Content:

```
Subject: You've been invited to join [Owner Name]'s Pingpal Family Plan

Hi [Member Name],

[Owner Name] has invited you to join their Pingpal Family Plan!

Your Invite Code: ABC123XYZ

Click here to create your account:
https://pingpal.com/signup?invite=ABC123XYZ

Or visit https://pingpal.com/signup and enter the invite code manually.

Once you create your account, you'll have full access to:
- Unlimited IT fixes
- Priority support
- Family dashboard
- All Pingpal features

Questions? Contact [Owner Name] or visit our help center.

Welcome to Pingpal!
```

### Files to Update:

1. **`app.py`** - Add email sending after `add_pending_family_member()`
2. **`requirements.txt`** - Add email library (e.g., `sendgrid`, `boto3` for SES)
3. **`.env`** - Add email service API keys
4. **`config.py`** - Add email configuration

### Priority: Medium

This is not blocking functionality - users can still share invite codes manually. However, automatic emails will significantly improve user experience.

---

**Reminder Created:** December 14, 2025
**Status:** Backend ready, email sending pending






