import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import App from './App';
import { completedState, journeyClientMock, stateDto } from './testHelpers/localApplication';

describe('App /scam-check route integration (S6-NI02)', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    window.history.replaceState({}, '', '/login');
  });

  test('redirects unauthenticated requests to /scam-check back to /login', () => {
    window.history.replaceState({}, '', '/scam-check');
    render(<App />);

    expect(screen.getByRole('heading', { name: 'Choose a local persona' })).toBeInTheDocument();
    expect(
      screen.queryByRole('heading', { name: /Scam & Fraud Message Check/i }),
    ).not.toBeInTheDocument();
    expect(window.location.pathname).toBe('/login');
  });

  test('redirects signed-in user with incomplete onboarding from /scam-check to /onboarding', async () => {
    const { client } = journeyClientMock(stateDto());
    window.history.replaceState({}, '', '/scam-check');
    render(<App client={client} />);

    fireEvent.click(screen.getByRole('button', { name: 'Sign in as learner-a' }));
    await screen.findByRole('heading', { name: 'Your local onboarding' });

    fireEvent.click(screen.getByRole('link', { name: 'Scam Check' }));
    await screen.findByRole('heading', { name: 'Your local onboarding' });
    expect(window.location.pathname).toBe('/onboarding');
    expect(screen.queryByTestId('scam-limitations-notice')).not.toBeInTheDocument();
  });

  test('renders ScamCheckPage via guarded /scam-check route and sidebar link for onboarded user', async () => {
    const { client } = journeyClientMock(completedState());
    render(<App client={client} />);

    fireEvent.click(screen.getByRole('button', { name: 'Sign in as learner-a' }));
    await screen.findByRole('heading', { name: 'Your local onboarding' });

    const navLink = screen.getByRole('link', { name: 'Scam Check' });
    expect(navLink).toHaveAttribute('href', '/scam-check');
    fireEvent.click(navLink);

    await waitFor(() => {
      expect(window.location.pathname).toBe('/scam-check');
    });

    expect(
      await screen.findByRole('heading', { name: /Scam & Fraud Message Check/i }),
    ).toBeInTheDocument();
    expect(screen.getByTestId('scam-limitations-notice')).toBeVisible();
    expect(screen.getByTestId('scam-input-section')).toBeInTheDocument();
  });
});
