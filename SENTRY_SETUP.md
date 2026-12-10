# Sentry Error Tracking Setup Guide for Pingpal

## What is Sentry?

**Sentry** is an error tracking and performance monitoring platform that helps you:
- **Catch errors in real-time** - Know immediately when something breaks
- **See detailed error reports** - Full stack traces, user context, and what led to the error
- **Track performance issues** - Slow API calls, database queries, page loads
- **Monitor user experience** - See which errors affect the most users

Think of it as a **24/7 watchdog** for your application that alerts you the moment something goes wrong, even before users report it.

## What is a Sentry DSN?

A **DSN (Data Source Name)** is a unique URL that looks like:
```
https://abc123def456@o123456.ingest.sentry.io/7890123
```

This URL tells Sentry:
- **Which project** to send errors to
- **Where to send them** (Sentry's servers)
- **Authentication** (who you are)

It's like an address where your application sends error reports.

## Why Do You Need It?

For Pingpal, Sentry will help you:

1. **Catch Bugs Before Users Do**
   - Know immediately when a command fails unexpectedly
   - See JavaScript errors in the browser
   - Track API errors and failures

2. **Understand What Went Wrong**
   - Full error stack traces
   - See exactly which line of code failed
   - View the user's browser, OS, and actions leading to the error

3. **Fix Issues Faster**
   - Get notified instantly when errors occur
   - See which errors affect the most users
   - Track if your fixes actually worked

4. **Improve User Experience**
   - Identify patterns (e.g., "Command execution fails on macOS 13.0")
   - See which features cause the most problems
   - Monitor performance bottlenecks

5. **Professional Monitoring**
   - Shows you take quality seriously
   - Helps you maintain a reliable service
   - Essential for a production application

## Step-by-Step Setup Instructions

### Step 1: Create a Sentry Account

1. **Go to Sentry**
   - Visit [sentry.io](https://sentry.io)
   - Click "Sign Up" (top right)

2. **Choose Sign-Up Method**
   - You can sign up with:
     - Email and password
     - Google account
     - GitHub account (recommended if you use GitHub)
   - Choose whichever is most convenient

3. **Complete Registration**
   - Enter your email and create a password (if using email)
   - Verify your email if required
   - Accept Sentry's terms of service

### Step 2: Create a Project

1. **After Signing Up**
   - Sentry will ask "What's your project's name?"
   - Enter: **"Pingpal"** or **"Pingpal Web App"**
   - Click "Create Project"

2. **Select Platform**
   - Choose **"JavaScript"** (since Pingpal is a web app)
   - You'll see options like:
     - React
     - Vue
     - Angular
     - **Vanilla JavaScript** ← Choose this one (or "Other" if available)

3. **Configure Project**
   - Project Name: **"Pingpal"**
   - Team: Use default or create a new one
   - Click "Create Project"

### Step 3: Get Your DSN

1. **After Creating Project**
   - Sentry will show you setup instructions
   - Look for a section that says "Configure" or "DSN"
   - You'll see a URL that looks like:
     ```
     https://abc123def456@o123456.ingest.sentry.io/7890123
     ```
   - **This is your DSN - copy it!**

2. **Alternative: Find DSN Later**
   - If you closed the setup screen:
     - Go to your Sentry dashboard
     - Click on your project ("Pingpal")
     - Go to **Settings** → **Client Keys (DSN)**
     - Copy the DSN shown there

### Step 4: Add DSN to Pingpal

1. **Open the file**: `templates/base.html` in your code editor

2. **Find the Sentry section** (around line 29-45)

3. **Replace `YOUR_SENTRY_DSN_HERE` with your actual DSN**:

   **Before:**
   ```javascript
   Sentry.init({
       dsn: "YOUR_SENTRY_DSN_HERE",
   ```

   **After (example with fake DSN):**
   ```javascript
   Sentry.init({
       dsn: "https://abc123def456@o123456.ingest.sentry.io/7890123",
   ```

4. **Save the file**

### Step 5: Test It Works

1. **Deploy your changes** (or run locally)

2. **Intentionally Trigger an Error** (for testing):
   - Open browser Developer Tools (F12)
   - Go to Console tab
   - Type: `throw new Error("Test error from Sentry")`
   - Press Enter

3. **Check Sentry Dashboard**
   - Go to [sentry.io](https://sentry.io)
   - Click on your project
   - Go to **Issues** in the left sidebar
   - You should see your test error appear within 30-60 seconds!

4. **Verify It's Working**
   - The error should show:
     - Error message
     - Stack trace
     - Browser and OS information
     - Timestamp

## Current Configuration Explained

The Sentry setup in your code includes:

```javascript
Sentry.init({
    dsn: "YOUR_SENTRY_DSN_HERE",
    environment: "production",        // Tells Sentry this is production
    tracesSampleRate: 0.1,           // Only track 10% of performance data (saves quota)
    beforeSend(event, hint) {
        // Don't send errors in development
        if (window.location.hostname === 'localhost' || 
            window.location.hostname === '127.0.0.1') {
            return null;  // Don't send error
        }
        return event;  // Send error
    }
});
```

**What this means:**
- **environment**: Helps you filter errors by environment (production, staging, development)
- **tracesSampleRate**: Only tracks 10% of performance data to save your quota (you can increase this later)
- **beforeSend**: Automatically filters out errors from localhost (so you don't spam Sentry during development)

## Sentry Free Tier Limits

Sentry's free tier (Hobby plan) includes:
- ✅ **5,000 errors per month** - Plenty for getting started
- ✅ **10,000 performance units** - Good for monitoring
- ✅ **1 project** - Perfect for Pingpal
- ✅ **30 days of error history**
- ✅ **Email alerts** - Get notified of new errors

**For Pingpal starting out, this is more than enough!**

## What Gets Tracked

Sentry automatically tracks:
- ✅ **JavaScript errors** - Uncaught exceptions, promise rejections
- ✅ **Network errors** - Failed API calls, timeouts
- ✅ **Browser errors** - Console errors, resource loading failures
- ✅ **User context** - Browser, OS, device, IP (anonymized)
- ✅ **Breadcrumbs** - User actions leading to the error

**For Pingpal specifically, this means:**
- Command execution failures
- API endpoint errors
- WebSocket connection issues
- Frontend JavaScript errors
- User interaction problems

## Advanced: Custom Error Tracking

You can also manually track errors in your code:

```javascript
// Track a specific error
try {
    // Some code that might fail
} catch (error) {
    Sentry.captureException(error);
}

// Track a custom message
Sentry.captureMessage("Something important happened", "info");

// Add user context
Sentry.setUser({
    id: user_id,
    email: user_email,
    username: user_name
});
```

We can add these later if you want more detailed tracking!

## Troubleshooting

**Problem**: "I don't see errors in Sentry"
- **Solution**: 
  - Make sure you replaced the DSN correctly (no extra spaces)
  - Check that you're not on localhost (errors are filtered out)
  - Wait 30-60 seconds for errors to appear
  - Check browser console for Sentry errors

**Problem**: "Sentry script not loading"
- **Solution**: 
  - Check your internet connection
  - Verify the Sentry CDN URL is correct in base.html
  - Check browser console for network errors

**Problem**: "Too many errors in development"
- **Solution**: 
  - The current setup already filters localhost errors
  - If you want to test locally, temporarily comment out the `beforeSend` function

**Problem**: "I'm hitting the free tier limit"
- **Solution**: 
  - Reduce `tracesSampleRate` to 0.05 (5%) or 0.01 (1%)
  - Filter out less important errors
  - Consider upgrading to paid plan if you're getting popular

## Next Steps After Setup

Once Sentry is working:

1. **Set Up Alerts**
   - Go to Settings → Alerts
   - Create email alerts for new errors
   - Set up Slack/Discord notifications (optional)

2. **Configure Release Tracking**
   - Track which version of your app has errors
   - Helps identify if new code introduced bugs

3. **Add Performance Monitoring**
   - Track slow API calls
   - Monitor page load times
   - Identify bottlenecks

4. **Set Up User Context**
   - Add user IDs to error reports
   - Helps you contact users affected by bugs

---

## Quick Reference

**Sentry Dashboard**: [sentry.io](https://sentry.io)  
**Documentation**: [docs.sentry.io](https://docs.sentry.io)  
**Support**: [forum.sentry.io](https://forum.sentry.io)

**Your DSN Location in Code**: `templates/base.html` (line ~37)

---

**Ready to set it up?** Follow the steps above, and when you have your DSN, let me know and I can help you add it to the code!






