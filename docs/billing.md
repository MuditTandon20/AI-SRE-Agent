# Plans, sign-up and payments

Everything here is off until you set it, and applies only to hosted workspaces (`HOSTED_WORKSPACES=true`). Self-hosting stays free under the MIT licence.

**While the Razorpay values are unset, the whole product is free.** The website then shows no prices, paid plans, refund page or mention of payment, and no card or paid hosting is needed. This is how the project runs today.

## Plans

| | Free | Pro | Team |
| --- | --- | --- | --- |
| Price a month | ₹0 | ₹799 | ₹2,499 |
| Investigations a month | 30 | 300 | 1,500 |
| Investigations a day | 10 | 60 | 300 |
| Alerts an hour | 20 | 120 | 600 |
| Stored incidents | 100 | 1,000 | 5,000 |
| History | 14 days | 60 days | 90 days |
| Model requests a day | 90 | 400 | 2,000 |

The numbers live in `ai_sre_agent/plans.json`. `web/lib/plans.json` must be an identical copy; a test checks this. Workspaces made from an invite keep their earlier limits with no monthly limit, and paying never lowers a limit.

Members use their own Groq key, so model cost is theirs. At full use, Pro works out at ₹2.66 an investigation and Team at ₹1.67.

### Compared with the market

Checked in December 2026, mostly from comparisons published by other vendors rather than the vendors' own price pages. Check again before quoting any of it. The website makes no comparison.

| Product | Reported price |
| --- | --- |
| Datadog Bits AI SRE | about $25–36 an investigation |
| Resolve AI, NeuBird | about $25–30 an investigation |
| incident.io | $15–25 a user a month |
| AWS DevOps Agent | [$0.0083 an agent-second](https://aws.amazon.com/devops-agent/pricing) |

Those products connect to live systems and include the model. This one reads only the evidence sent to it, so the lower price is partly for a smaller product.

## How a payment works

1. A member chooses a plan on **Plan & account**. The API checks that the Razorpay plan is monthly, in INR and exactly the price shown, then creates a subscription and returns Razorpay's own payment page. Card details never reach this application.
2. Razorpay calls `POST /webhooks/razorpay`. The API verifies the signature over the raw body.
3. Only a `subscription.charged` event adds paid time, and paid time only moves forward, so repeated or late events are harmless.
4. Access lasts until the paid date plus three days of grace, then returns to the base plan.

Cancelling stops renewal and keeps the time already paid for. Deleting a workspace stops the subscription first, then removes everything stored for it.

## Turn it on

1. **Host it where payments are allowed.** Vercel's Hobby plan is for non-commercial use ([fair use](https://vercel.com/docs/limits/fair-use-guidelines)). Move to Pro before charging anyone.
2. **Update the database first.** Run `python scripts/setup_neon.py`, which applies migration 009, and only then deploy the new API. The new API does not work on the old schema. The old API keeps serving requests on the new one, but its `/ready` check and the demo runner fail until the new code is deployed, so [pause the runner first](hosted-demo.md).
3. **Create the Razorpay plans.** In test mode, create two monthly plans of exactly ₹799 and ₹2,499.
4. **Add a webhook** to `https://<your API address>/webhooks/razorpay` with a new secret and all `subscription.*` events.
5. **Set the API variables:** `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_PLAN_PRO` and `RAZORPAY_PLAN_TEAM`. Set all five or none.
6. **Set the website variables:** `BUSINESS_NAME`, `SUPPORT_EMAIL` and `BUSINESS_ADDRESS`. They appear on the public terms, privacy and refund pages.
7. **Review those three pages.** They are drafts, not legal advice. The refund page promises a full refund within seven days of the first payment. The software does not send refunds; you make them in Razorpay.
8. **Test a payment** in test mode, then repeat steps 3–5 with live values.

`OPEN_SIGNUP=true` lets anyone create a Free workspace, up to `SIGNUPS_PER_DAY` (25) a day in total. Without it, people need an invite. There is no email check or CAPTCHA, so watch new workspaces after turning it on.

## Support

A member who forgot their password cannot reset it alone, because no email address is stored. After confirming who is asking:

```powershell
python scripts/reset_password.py username
```

It asks you for a temporary password without showing it, and ends their sessions. Send it to them privately.

Why Razorpay: Stripe accounts in India are [by invitation only](https://support.stripe.com/questions/stripe-accounts-are-invite-only-in-india).
