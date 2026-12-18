import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '@/components/ProtectedRoute';
import { AppLayout } from '@/layouts/AppLayout';
import { AuthLayout } from '@/layouts/AuthLayout';
import { LoginPage } from '@/pages/LoginPage';
import { HomeDashboardPage } from '@/pages/HomeDashboardPage';
import { CookbookPage } from '@/pages/CookbookPage';
import { AddRecipePage } from '@/pages/AddRecipePage';
import { RecordRecipePage } from '@/pages/RecordRecipePage';
import { RecipeEditorPage } from '@/pages/RecipeEditorPage';
import { RecipeDetailsPage } from '@/pages/RecipeDetailsPage';
import { FamilyCirclePage } from '@/pages/FamilyCirclePage';
import { JoinFamilyPage } from '@/pages/JoinFamilyPage';
import { AskDadiPage } from '@/pages/AskDadiPage';
import { ProfileSettingsPage } from '@/pages/ProfileSettingsPage';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AuthLayout />}>
          <Route path="/login" element={<LoginPage />} />
        </Route>

        <Route element={<ProtectedRoute />}>
          <Route element={<AppLayout />}>
            <Route path="/" element={<HomeDashboardPage />} />
            <Route path="/cookbook" element={<CookbookPage />} />
            <Route path="/add-recipe" element={<AddRecipePage />} />
            <Route path="/record" element={<RecordRecipePage />} />
            <Route path="/editor" element={<RecipeEditorPage />} />
            <Route path="/recipes/:recipeId" element={<RecipeDetailsPage />} />
            <Route path="/recipes/:recipeId/edit" element={<RecipeEditorPage />} />
            <Route path="/family" element={<FamilyCirclePage />} />
            <Route path="/join" element={<JoinFamilyPage />} />
            <Route path="/ask-dadi" element={<AskDadiPage />} />
            <Route path="/profile" element={<ProfileSettingsPage />} />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
