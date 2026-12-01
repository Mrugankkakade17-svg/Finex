import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import App from './App';
import { completedState, journeyClientMock, stateDto } from './testHelpers/localApplication';

describe('App /digital-twin route integration', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    window.history.replaceState({}, '', '/login');
  });

  test('redirects unauthenticated requests to /digital-twin back to /login', () => {
    window.history.replaceState({}, '', '/digital-twin');
    render(<App />);

    expect(screen.getByRole('heading', { name: 'Choose a local persona' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Digital Twin & What-If Simulator/i })).not.toBeInTheDocument();
    expect(window.location.pathname).toBe('/login');
  });

  test('redirects signed-in user with incomplete onboarding from /digital-twin to /onboarding', async () => {
    const { client } = journeyClientMock(stateDto());
    window.history.replaceState({}, '', '/digital-twin');
    render(<App client={client} />);

    // Guard redirects unauthenticated /digital-twin to /login; sign in and navigate to /digital-twin
    fireEvent.click(screen.getByRole('button', { name: 'Sign in as learner-a' }));
    await screen.findByRole('heading', { name: 'Your local onboarding' });

    fireEvent.click(screen.getByRole('link', { name: 'Digital Twin' }));
    await screen.findByRole('heading', { name: 'Your local onboarding' });
    expect(window.location.pathname).toBe('/onboarding');
    expect(screen.queryByTestId('twin-simulated-banner')).not.toBeInTheDocument();
  });

  test('renders DigitalTwinPage via guarded /digital-twin route and sidebar navigation for onboarded user', async () => {
    const { client } = journeyClientMock(completedState());
    render(<App client={client} />);

    fireEvent.click(screen.getByRole('button', { name: 'Sign in as learner-a' }));
    await screen.findByRole('heading', { name: 'Your local onboarding' });

    const navLink = screen.getByRole('link', { name: 'Digital Twin' });
    expect(navLink).toHaveAttribute('href', '/digital-twin');
    fireEvent.click(navLink);

    await waitFor(() => {
      expect(window.location.pathname).toBe('/digital-twin');
    });

    expect(
      await screen.findByRole('heading', { name: /Digital Twin & What-If Simulator/i })
    ).toBeInTheDocument();
    expect(screen.getByTestId('twin-simulated-banner')).toBeVisible();
    expect(await screen.findByTestId('twin-snapshot-section')).toBeInTheDocument();
    expect(screen.getByTestId('whatif-simulator-section')).toBeInTheDocument();
  });

  test('allows direct navigation to /digital-twin once session and onboarding are verified', async () => {
    const { client } = journeyClientMock(completedState());
    render(<App client={client} />);

    fireEvent.click(screen.getByRole('button', { name: 'Sign in as learner-a' }));
    await screen.findByRole('heading', { name: 'Your local onboarding' });

    fireEvent.click(screen.getByRole('link', { name: 'Dashboard' }));
    await screen.findByRole('heading', { name: /Your learning space/i });

    fireEvent.click(screen.getByRole('link', { name: 'Digital Twin' }));
    expect(
      await screen.findByRole('heading', { name: /Digital Twin & What-If Simulator/i })
    ).toBeInTheDocument();
    expect(window.location.pathname).toBe('/digital-twin');
  });
});