import { NextApiRequest, NextApiResponse } from 'next';
import axios from 'axios';

export default async function handler(req: NextApiRequest, res: NextApiResponse) {
  const code = req.query.code;
  if (!code) {
    return res.status(400).send('Missing code from Slack');
  }

  try {
    const result = await axios.get('https://slack.com/api/oauth.v2.access', {
      params: {
        client_id: process.env.NEXT_PUBLIC_SLACK_CLIENT_ID,
        client_secret: process.env.SLACK_CLIENT_SECRET,
        code,
        redirect_uri: process.env.NEXT_PUBLIC_SLACK_REDIRECT_URI,
      },
    });

    const data = result.data;
    if (!data.ok) {
      return res.status(500).json({ error: 'Slack auth failed', details: data });
    }

    await axios.post(process.env.NEXT_PUBLIC_BACKEND_AUTH_URL || 'http://localhost:8000/auth/save', {
      team_id: data.team.id,
      team_name: data.team.name,
      access_token: data.access_token,
    });

    return res.redirect('/?installed=success');
  } catch (err) {
    console.error(err);
    return res.status(500).json({ error: 'Slack OAuth redirect failed' });
  }
}