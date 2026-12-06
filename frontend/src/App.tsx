import { useState } from "react";
import { Link, NavLink, Route, Routes } from "react-router-dom";
import RecipeListPage from "./pages/RecipeListPage";
import RecipeDetailPage from "./pages/RecipeDetailPage";
import RecipeFormPage from "./pages/RecipeFormPage";
import MealSearchPage from "./pages/MealSearchPage";
import Logo from "./components/Logo";
import HeaderSearch from "./components/HeaderSearch";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import { api } from "./api";

export default function App() {
  return (
    <AuthProvider>
      <AppContent />
    </AuthProvider>
  );
}

function AppContent() {
  const { session, error: authError, refresh, updateSession } = useAuth();
  const [logoutError, setLogoutError] = useState<string | null>(null);

  async function handleLogout() {
    setLogoutError(null);
    try {
      updateSession(await api.logout());
    } catch (error) {
      setLogoutError((error as Error).message);
    }
  }

  return (
    <>
      <header className="site-header">
        <div className="site-header__inner">
          <Link to="/" className="logo" aria-label="Recipe App home">
            <Logo />
          </Link>
          <div className="site-header__right">
            <HeaderSearch />
            <nav className="main-nav" aria-label="Main navigation">
              <NavLink to="/" end>
                Home
              </NavLink>
              <NavLink to="/meals/search">Browse recipes</NavLink>
              <NavLink to="/my-recipes">My recipes</NavLink>
              <NavLink to="/new">New recipe</NavLink>
              {session?.account_type === "registered" ? (
                <button className="text-button" type="button" onClick={handleLogout}>
                  Sign out
                </button>
              ) : (
                <>
                  <NavLink to="/login">Log in</NavLink>
                  <NavLink to="/signup">Sign up</NavLink>
                </>
              )}
            </nav>
          </div>
        </div>
      </header>
      {session?.account_type === "anonymous" && (
        <p className="guest-notice">
          You're using a guest account.{" "}
          <Link to="/signup">Create an account</Link> to keep your recipes.
        </p>
      )}
      {authError && (
        <div className="auth-alert" role="alert">
          Could not load your account: {authError}{" "}
          <button type="button" className="text-button" onClick={() => void refresh()}>
            Retry
          </button>
        </div>
      )}
      {logoutError && <p className="auth-alert" role="alert">Could not sign out: {logoutError}</p>}
      <div className="tagline-band">
        <span>Search it</span>
        <span className="tagline-band__script">cook it</span>
        <span>love it</span>
      </div>
      <main className="container">
        <Routes>
          <Route path="/" element={<MealSearchPage />} />
          <Route path="/meals/search" element={<MealSearchPage />} />
          <Route path="/my-recipes" element={<RecipeListPage />} />
          <Route path="/my-recipes/new" element={<RecipeFormPage />} />
          <Route path="/new" element={<RecipeFormPage />} />
          <Route path="/recipes/:id" element={<RecipeDetailPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<RegisterPage />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
    </>
  );
}
