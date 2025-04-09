import Head from 'next/head'

export default function Home() {
  const clientId = process.env.NEXT_PUBLIC_SLACK_CLIENT_ID;
  const redirectUri = process.env.NEXT_PUBLIC_SLACK_REDIRECT_URI;

  return (
    <div style={{ fontFamily: 'sans-serif', padding: '2rem' }}>
      <Head>
        <title>Slack Summary Bot</title>
      </Head>

      <h1>🤖 Slack Summary Bot</h1>
      <p>This bot summarizes noisy Slack channels using GPT-4.</p>

      <a
        href={`https://slack.com/oauth/v2/authorize?client_id=${clientId}&scope=commands,channels:history,chat:write,conversations.replies&redirect_uri=${redirectUri}`}
        style={{ display: 'inline-block', marginTop: '20px', padding: '10px 20px', backgroundColor: '#4A154B', color: '#fff', borderRadius: '5px', textDecoration: 'none' }}
      >
        ➕ Add to Slack
      </a>
    </div>
  )
}