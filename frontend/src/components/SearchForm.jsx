import { useState } from 'react'
import { Search, Loader2, Building2, Briefcase } from 'lucide-react'

export default function SearchForm({ onSearch, isSearching }) {
    const [title, setTitle] = useState('')
    const [company, setCompany] = useState('')

    const handleSubmit = (e) => {
        e.preventDefault()
        if (title.trim() && company.trim() && !isSearching) {
            onSearch(title.trim(), company.trim())
        }
    }

    return (
        <div className="card p-8">
            <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 rounded-lg bg-indigo-50 flex items-center justify-center">
                    <Search className="w-5 h-5 text-indigo-600" />
                </div>
                <div>
                    <h2 className="text-lg font-bold text-gray-900">Find a person</h2>
                    <p className="text-sm text-gray-500">Search by job title & company</p>
                </div>
            </div>

            <form onSubmit={handleSubmit} className="space-y-5">
                <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-2">
                        <Briefcase className="w-4 h-4 inline mr-1.5 text-gray-400 -mt-0.5" />
                        Designation / Title
                    </label>
                    <input
                        type="text"
                        className="input-field"
                        placeholder='e.g. "CEO", "Chief Marketing Officer"'
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                        disabled={isSearching}
                    />
                </div>

                <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-2">
                        <Building2 className="w-4 h-4 inline mr-1.5 text-gray-400 -mt-0.5" />
                        Company Name
                    </label>
                    <input
                        type="text"
                        className="input-field"
                        placeholder='e.g. "OpenAI", "Tesla"'
                        value={company}
                        onChange={(e) => setCompany(e.target.value)}
                        disabled={isSearching}
                    />
                </div>

                <button
                    type="submit"
                    disabled={isSearching || !title.trim() || !company.trim()}
                    className="btn-primary w-full justify-center mt-2"
                >
                    {isSearching ? (
                        <>
                            <Loader2 className="w-5 h-5 spinner" />
                            Agents working...
                        </>
                    ) : (
                        <>
                            <Search className="w-5 h-5" />
                            Search Person
                        </>
                    )}
                </button>
            </form>
        </div>
    )
}
