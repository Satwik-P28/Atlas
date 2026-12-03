import Std
set_option autoImplicit false
namespace Research

def axisRegret (x d : Nat) : Nat := max (3*x) (2*(d-x))

theorem scaled_axis_lower_bound (x d : Nat) (hx : x ≤ d) :
    6*d ≤ 5*axisRegret x d := by
  have h1 : 3*x ≤ axisRegret x d := Nat.le_max_left _ _
  have h2 : 2*(d-x) ≤ axisRegret x d := Nat.le_max_right _ _
  omega

theorem scaled_axis_attains (k : Nat) :
    axisRegret (2*k) (5*k) = 6*k := by
  have h : 5*k - 2*k = 3*k := by omega
  have he : 3*(2*k) = 2*(3*k) := by omega
  rw [axisRegret, h, he, Nat.max_self]
  omega

theorem scaled_two_axis_lower_bound (x y d : Nat) (hx : x ≤ d) (hy : y ≤ d) :
    12*d ≤ 5*(axisRegret x d + axisRegret y d) := by
  have h1 := scaled_axis_lower_bound x d hx
  have h2 := scaled_axis_lower_bound y d hy
  omega

#print axioms scaled_axis_lower_bound
#print axioms scaled_axis_attains
#print axioms scaled_two_axis_lower_bound
end Research
